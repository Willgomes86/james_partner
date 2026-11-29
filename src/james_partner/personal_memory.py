from __future__ import annotations

import hashlib
import io
import json
import math
import re
import threading
import uuid
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken


KEYRING_SERVICE = "James Partner"
KEYRING_ACCOUNT = "vault-encryption-key"
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_BYTES = 75 * 1024 * 1024
SUPPORTED_TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json"}
PROJECT_SUFFIXES = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".java", ".cs", ".go",
    ".rs", ".php", ".rb", ".kt", ".kts", ".sql", ".graphql", ".html",
    ".css", ".scss", ".vue", ".svelte", ".sh", ".ps1", ".bat", ".yaml",
    ".yml", ".toml", ".ini", ".cfg", ".md", ".txt", ".json",
}
PROJECT_FILENAMES = {
    "dockerfile", "makefile", "procfile", "requirements.txt", "pyproject.toml",
    "package.json", "composer.json", "gemfile", "cargo.toml", "go.mod",
}
EXCLUDED_PROJECT_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules", "vendor",
    "dist", "build", "target", ".cache", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "__pycache__", "coverage", ".next", ".nuxt",
}
MAX_PROJECT_FILES = 2_000
MAX_PROJECT_FILE_BYTES = 512 * 1024
MAX_PROJECT_CHARACTERS = 1_200_000


@dataclass(slots=True)
class PersonalProfile:
    full_name: str = ""
    professional_title: str = ""
    location: str = ""
    linkedin_url: str = ""
    desired_roles: str = ""
    skills: str = ""
    work_preferences: str = ""
    salary_floor: str = ""
    salary_target: str = ""
    salary_currency: str = "BRL"
    vacancy_text: str = ""
    personal_notes: str = ""


@dataclass(slots=True)
class PersonalDocument:
    id: str
    name: str
    kind: str
    text: str
    sha256: str
    imported_at: str


@dataclass(slots=True)
class ProjectChunk:
    path: str
    text: str


@dataclass(slots=True)
class PersonalProject:
    id: str
    name: str
    root_path: str
    indexed_at: str
    files_indexed: int
    overview: str = ""
    chunks: list[ProjectChunk] = field(default_factory=list)


@dataclass(slots=True)
class PersonIdentity:
    id: str
    name: str
    role: str
    face_embeddings: list[list[float]] = field(default_factory=list)
    created_at: str = ""
    last_seen_at: str = ""


@dataclass(slots=True)
class SecurityAuditEvent:
    id: str
    created_at: str
    actor_id: str
    actor_name: str
    action: str
    outcome: str
    detail: str


@dataclass(slots=True)
class VaultData:
    version: int = 3
    profile: PersonalProfile = field(default_factory=PersonalProfile)
    documents: list[PersonalDocument] = field(default_factory=list)
    projects: list[PersonalProject] = field(default_factory=list)
    identities: list[PersonIdentity] = field(default_factory=list)
    security_audit: list[SecurityAuditEvent] = field(default_factory=list)


class PersonalVault:
    """Encrypted local storage for the user's profile and imported documents."""

    def __init__(self, data_dir: Path, *, encryption_key: bytes | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / "personal.vault"
        self._key = encryption_key or self._load_or_create_key()
        self._fernet = Fernet(self._key)
        self._storage_lock = threading.RLock()
        self._data = self._load()

    @property
    def profile(self) -> PersonalProfile:
        return self._data.profile

    @property
    def documents(self) -> tuple[PersonalDocument, ...]:
        return tuple(self._data.documents)

    @property
    def projects(self) -> tuple[PersonalProject, ...]:
        return tuple(self._data.projects)

    @property
    def identities(self) -> tuple[PersonIdentity, ...]:
        return tuple(self._data.identities)

    @property
    def security_audit(self) -> tuple[SecurityAuditEvent, ...]:
        return tuple(reversed(self._data.security_audit))

    @property
    def owner_identity(self) -> PersonIdentity | None:
        return next(
            (identity for identity in self._data.identities if identity.role == "owner"),
            None,
        )

    def update_profile(self, **values: str) -> PersonalProfile:
        valid_fields = set(PersonalProfile.__dataclass_fields__)
        for name, value in values.items():
            if name in valid_fields:
                setattr(self._data.profile, name, str(value).strip())
        self._save()
        return self._data.profile

    def add_identity(
        self,
        name: str,
        *,
        role: str,
        face_embeddings: list[list[float]],
    ) -> PersonIdentity:
        clean_name = name.strip()
        clean_role = role.strip().casefold()
        if not clean_name:
            raise ValueError("Informe o nome da pessoa.")
        if clean_role not in {"owner", "guest"}:
            raise ValueError("O papel deve ser owner ou guest.")
        if clean_role == "owner" and self.owner_identity is not None:
            raise ValueError("Já existe um proprietário facial cadastrado.")
        embeddings = _validate_face_embeddings(face_embeddings)
        if not embeddings:
            raise ValueError("Nenhuma representação facial válida foi capturada.")
        now = datetime.now(timezone.utc).isoformat()
        identity = PersonIdentity(
            id=uuid.uuid4().hex[:16],
            name=clean_name,
            role=clean_role,
            face_embeddings=embeddings,
            created_at=now,
            last_seen_at=now,
        )
        self._data.identities.append(identity)
        self._save()
        return identity

    def update_identity_face(
        self, identity_id: str, face_embeddings: list[list[float]]
    ) -> PersonIdentity:
        identity = self.get_identity(identity_id)
        identity.face_embeddings = _validate_face_embeddings(face_embeddings)
        identity.last_seen_at = datetime.now(timezone.utc).isoformat()
        self._save()
        return identity

    def get_identity(self, identity_id: str) -> PersonIdentity:
        identity = next(
            (current for current in self._data.identities if current.id == identity_id),
            None,
        )
        if identity is None:
            raise ValueError("Identidade não encontrada.")
        return identity

    def mark_identity_seen(self, identity_id: str) -> None:
        identity = self.get_identity(identity_id)
        identity.last_seen_at = datetime.now(timezone.utc).isoformat()
        self._save()

    def remove_identity(self, identity_id: str) -> bool:
        before = len(self._data.identities)
        self._data.identities = [
            identity for identity in self._data.identities if identity.id != identity_id
        ]
        changed = len(self._data.identities) != before
        if changed:
            self._save()
        return changed

    def log_security_event(
        self,
        *,
        actor_id: str,
        actor_name: str,
        action: str,
        outcome: str,
        detail: str,
    ) -> SecurityAuditEvent:
        event = SecurityAuditEvent(
            id=uuid.uuid4().hex[:16],
            created_at=datetime.now(timezone.utc).isoformat(),
            actor_id=actor_id,
            actor_name=actor_name,
            action=action,
            outcome=outcome,
            detail=detail.strip()[:2_000],
        )
        self._data.security_audit.append(event)
        self._data.security_audit = self._data.security_audit[-1_000:]
        self._save()
        return event

    def import_file(self, source: Path, *, kind: str = "documento") -> PersonalDocument:
        source = Path(source)
        size = source.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ValueError("O arquivo excede o limite de 25 MB.")
        raw = source.read_bytes()
        text = self._extract(raw, source.suffix.casefold(), source.name)
        cleaned = _clean_text(text)
        if not cleaned:
            raise ValueError("Não encontrei texto legível nesse arquivo.")
        digest = hashlib.sha256(raw).hexdigest()
        existing = next(
            (document for document in self._data.documents if document.sha256 == digest),
            None,
        )
        if existing:
            return existing
        document = PersonalDocument(
            id=digest[:16],
            name=source.name,
            kind=kind.strip() or "documento",
            text=cleaned,
            sha256=digest,
            imported_at=datetime.now(timezone.utc).isoformat(),
        )
        self._data.documents.append(document)
        self._save()
        return document

    def remove_document(self, document_id: str) -> bool:
        before = len(self._data.documents)
        self._data.documents = [
            document for document in self._data.documents if document.id != document_id
        ]
        changed = len(self._data.documents) != before
        if changed:
            self._save()
        return changed

    def index_project(self, root: Path) -> PersonalProject:
        resolved = Path(root).expanduser().resolve(strict=True)
        if not resolved.is_dir():
            raise ValueError("Selecione a pasta raiz de um projeto.")
        project = _build_project_index(resolved)
        existing_index = next(
            (
                index
                for index, current in enumerate(self._data.projects)
                if current.id == project.id
            ),
            None,
        )
        if existing_index is None:
            self._data.projects.append(project)
        else:
            self._data.projects[existing_index] = project
        self._save()
        return project

    def index_projects_root(self, root: Path) -> list[PersonalProject]:
        resolved = Path(root).expanduser().resolve(strict=True)
        if not resolved.is_dir():
            raise ValueError("Selecione uma pasta que contenha seus projetos.")
        projects: list[PersonalProject] = []
        for child in sorted(resolved.iterdir(), key=lambda path: path.name.casefold()):
            if not child.is_dir() or child.name.casefold() in EXCLUDED_PROJECT_DIRS:
                continue
            if not _looks_like_project(child):
                continue
            projects.append(self.index_project(child))
        if not projects and _looks_like_project(resolved):
            projects.append(self.index_project(resolved))
        return projects

    def refresh_project(self, project_id: str) -> PersonalProject:
        project = next(
            (current for current in self._data.projects if current.id == project_id),
            None,
        )
        if project is None:
            raise ValueError("Projeto não encontrado na memória.")
        return self.index_project(Path(project.root_path))

    def remove_project(self, project_id: str) -> bool:
        before = len(self._data.projects)
        self._data.projects = [
            project for project in self._data.projects if project.id != project_id
        ]
        changed = len(self._data.projects) != before
        if changed:
            self._save()
        return changed

    def relevant_context(self, query: str, *, max_characters: int = 9_000) -> str:
        query_terms = _terms(query)
        project_intent = _has_project_intent(query_terms)
        profile = self._profile_context(query_terms)
        scored: list[tuple[float, PersonalDocument]] = []
        for document in self._data.documents:
            document_terms = _terms(f"{document.name} {document.kind} {document.text}")
            overlap = len(query_terms & document_terms)
            personal_intent = bool(
                query_terms
                & {
                    "curriculo",
                    "experiencia",
                    "linkedin",
                    "vaga",
                    "salario",
                    "salarial",
                    "pretensao",
                    "carreira",
                    "habilidades",
                    "perfil",
                }
            )
            score = overlap + (1.5 if personal_intent else 0.0)
            if score > 0:
                scored.append((score, document))
        scored.sort(key=lambda item: item[0], reverse=True)

        blocks = [profile] if profile else []
        remaining = max_characters - len(profile)
        if project_intent:
            project_context = self._project_context(query_terms, remaining)
            if project_context:
                blocks.append(project_context)
                remaining -= len(project_context)
        for _, document in scored[:4]:
            if remaining <= 200:
                break
            excerpt = _best_excerpt(document.text, query_terms, min(2_400, remaining))
            block = f"DOCUMENTO {document.kind.upper()} — {document.name}:\n{excerpt}"
            blocks.append(block)
            remaining -= len(block)
        if not project_intent:
            project_context = self._project_context(query_terms, remaining)
            if project_context:
                blocks.append(project_context)
        return "\n\n".join(blocks).strip()

    def _project_context(self, query_terms: set[str], limit: int) -> str:
        if limit <= 300 or not self._data.projects:
            return ""
        project_intent = _has_project_intent(query_terms)
        effective_terms = _expand_project_terms(query_terms)
        if query_terms & {"vaga", "cargo", "curriculo"}:
            effective_terms.update(_terms(self._data.profile.vacancy_text))
        scored: list[tuple[float, PersonalProject, ProjectChunk]] = []
        for project in self._data.projects:
            project_terms = _terms(project.name)
            searchable_chunks = list(project.chunks)
            if project.overview:
                searchable_chunks.insert(
                    0, ProjectChunk(path="<visão extraída do código>", text=project.overview)
                )
            for chunk in searchable_chunks:
                searchable_text = f"{chunk.path}\n{chunk.text}".casefold()
                overlap = _term_overlap_count(searchable_text, effective_terms)
                name_overlap = len(effective_terms & project_terms)
                score = overlap * 4.0 + name_overlap * 5.0
                score += _project_evidence_bonus(
                    chunk, effective_terms, searchable_text=searchable_text
                )
                if project_intent and chunk.path == "<visão extraída do código>":
                    score += 3.0
                if project_intent and Path(chunk.path).name.casefold() in {
                    "readme.md", "pyproject.toml", "requirements.txt", "package.json"
                }:
                    score += 1.0
                if score > 0:
                    scored.append((score, project, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)

        if not scored and not project_intent:
            return ""
        blocks = [
            "EVIDÊNCIAS LOCAIS DOS PROJETOS CADASTRADOS PELO USUÁRIO. "
            "Só afirme uma experiência quando ela estiver comprovada abaixo:"
        ]
        used = len(blocks[0])
        seen: set[tuple[str, str]] = set()
        for _, project, chunk in scored[:12]:
            key = (project.id, chunk.path)
            if key in seen:
                continue
            prefix = f"PROJETO {project.name} — arquivo {chunk.path}:\n"
            available = min(1_500, limit - used - len(prefix) - 2)
            if available <= 100:
                continue
            excerpt = _best_excerpt(chunk.text, effective_terms, available)
            block = f"{prefix}{excerpt}"
            if used + len(block) > limit:
                continue
            seen.add(key)
            blocks.append(block)
            used += len(block)
            if len(blocks) >= 9 or limit - used < 300:
                break

        if len(blocks) == 1 and project_intent:
            catalog = ", ".join(project.name for project in self._data.projects)
            blocks.append(f"PROJETOS CADASTRADOS: {catalog}")
        return "\n\n".join(blocks)

    def _profile_context(self, query_terms: set[str]) -> str:
        profile = self._data.profile
        labels = {
            "full_name": "Nome",
            "professional_title": "Título profissional",
            "location": "Localização",
            "linkedin_url": "LinkedIn",
            "desired_roles": "Cargos desejados",
            "skills": "Competências",
            "work_preferences": "Preferências de trabalho",
            "salary_floor": "Piso salarial pessoal",
            "salary_target": "Pretensão salarial",
            "salary_currency": "Moeda",
            "vacancy_text": "Vaga em análise",
            "personal_notes": "Notas pessoais",
        }
        salary_intent = bool(
            query_terms & {"salario", "salarial", "pretensao", "remuneracao", "vaga"}
        )
        lines: list[str] = []
        for name, label in labels.items():
            value = getattr(profile, name)
            if not value:
                continue
            if name in {"salary_floor", "salary_target", "salary_currency", "vacancy_text"}:
                if not salary_intent:
                    continue
            lines.append(f"{label}: {value}")
        return "PERFIL PESSOAL CONFIRMADO PELO USUÁRIO:\n" + "\n".join(lines) if lines else ""

    def _extract(self, raw: bytes, suffix: str, name: str) -> str:
        if suffix in SUPPORTED_TEXT_SUFFIXES:
            return _decode_text(raw)
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        if suffix == ".docx":
            from docx import Document

            document = Document(io.BytesIO(raw))
            return "\n".join(paragraph.text for paragraph in document.paragraphs)
        if suffix == ".zip":
            return self._extract_zip(raw)
        raise ValueError(
            f"Formato não suportado ({suffix or name}). Use PDF, DOCX, TXT, MD, CSV, JSON ou ZIP."
        )

    def _extract_zip(self, raw: bytes) -> str:
        blocks: list[str] = []
        total = 0
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                total += info.file_size
                if total > MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise ValueError("O conteúdo descompactado excede o limite de 75 MB.")
                suffix = Path(info.filename).suffix.casefold()
                if suffix not in SUPPORTED_TEXT_SUFFIXES:
                    continue
                content = archive.read(info)
                blocks.append(f"ARQUIVO {Path(info.filename).name}:\n{_decode_text(content)}")
        if not blocks:
            raise ValueError("O ZIP não contém arquivos de texto/CSV/JSON compatíveis.")
        return "\n\n".join(blocks)

    def _load_or_create_key(self) -> bytes:
        try:
            import keyring

            stored = keyring.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
            if stored:
                return stored.encode("ascii")
            key = Fernet.generate_key()
            keyring.set_password(KEYRING_SERVICE, KEYRING_ACCOUNT, key.decode("ascii"))
            return key
        except Exception as exc:
            raise RuntimeError(
                "Não consegui acessar o Gerenciador de Credenciais do Windows para "
                f"proteger a memória pessoal: {exc}"
            ) from exc

    def _load(self) -> VaultData:
        if not self.path.exists():
            return VaultData()
        try:
            raw = self._fernet.decrypt(self.path.read_bytes())
            payload: dict[str, Any] = json.loads(raw.decode("utf-8"))
            profile = PersonalProfile(**payload.get("profile", {}))
            documents = [
                PersonalDocument(**document) for document in payload.get("documents", [])
            ]
            projects = []
            for project_payload in payload.get("projects", []):
                chunks = [
                    ProjectChunk(**chunk) for chunk in project_payload.get("chunks", [])
                ]
                projects.append(
                    PersonalProject(
                        id=project_payload["id"],
                        name=project_payload["name"],
                        root_path=project_payload["root_path"],
                        indexed_at=project_payload["indexed_at"],
                        files_indexed=int(project_payload.get("files_indexed", 0)),
                        overview=str(project_payload.get("overview", "")),
                        chunks=chunks,
                    )
                )
            identities = [
                PersonIdentity(
                    id=identity["id"],
                    name=identity["name"],
                    role=identity["role"],
                    face_embeddings=_validate_face_embeddings(
                        identity.get("face_embeddings", [])
                    ),
                    created_at=identity.get("created_at", ""),
                    last_seen_at=identity.get("last_seen_at", ""),
                )
                for identity in payload.get("identities", [])
            ]
            security_audit = [
                SecurityAuditEvent(**event)
                for event in payload.get("security_audit", [])
            ]
            return VaultData(
                version=max(3, int(payload.get("version", 1))),
                profile=profile,
                documents=documents,
                projects=projects,
                identities=identities,
                security_audit=security_audit,
            )
        except (InvalidToken, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "A memória pessoal existe, mas não pôde ser descriptografada."
            ) from exc

    def _save(self) -> None:
        with self._storage_lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(asdict(self._data), ensure_ascii=False).encode("utf-8")
            encrypted = self._fernet.encrypt(payload)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_bytes(encrypted)
            temporary.replace(self.path)


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _validate_face_embeddings(values: list[list[float]]) -> list[list[float]]:
    validated: list[list[float]] = []
    for embedding in values[:12]:
        try:
            vector = [float(value) for value in embedding]
        except (TypeError, ValueError):
            continue
        if len(vector) != 128 or not all(math.isfinite(value) for value in vector):
            continue
        length = math.sqrt(sum(value * value for value in vector))
        if length <= 1e-8:
            continue
        validated.append([value / length for value in vector])
    return validated


def _clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _terms(text: str) -> set[str]:
    import unicodedata

    decomposed = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(char for char in decomposed if not unicodedata.combining(char))
    return {token for token in re.findall(r"[a-z0-9]+", normalized) if len(token) > 2}


def _expand_project_terms(query_terms: set[str]) -> set[str]:
    expanded = set(query_terms)
    aliases = {
        "fila": {"celery", "rabbitmq", "redis", "kafka", "amqp", "worker"},
        "filas": {"celery", "rabbitmq", "redis", "kafka", "amqp", "worker"},
        "assincrono": {"celery", "async", "worker", "queue"},
        "assincrona": {"celery", "async", "worker", "queue"},
        "assincronos": {"celery", "async", "worker", "queue"},
        "assincronas": {"celery", "async", "worker", "queue"},
        "tarefas": {"celery", "worker", "jobs", "tasks"},
        "api": {"fastapi", "flask", "django", "rest", "graphql", "endpoint"},
        "apis": {"fastapi", "flask", "django", "rest", "graphql", "endpoint"},
        "automacao": {"selenium", "playwright", "scraping", "browser"},
        "dados": {"pandas", "numpy", "sql", "postgresql", "mysql", "mongodb"},
        "frontend": {"react", "vue", "angular", "next", "typescript"},
    }
    for term in query_terms:
        expanded.update(aliases.get(term, set()))
    return expanded


def _has_project_intent(query_terms: set[str]) -> bool:
    explicit_project_intent = bool(
        query_terms
        & {
            "projeto",
            "projetos",
            "utilizei",
            "utilizo",
            "utiliza",
            "utilizou",
            "utilizar",
            "usei",
            "usou",
            "implementei",
            "implementou",
            "trabalhei",
            "trabalhou",
            "atuei",
            "atuou",
            "portfolio",
        }
    )
    technical_experience = bool(
        query_terms & {"experiencia", "experiencias"}
        and query_terms
        & {
            "api", "apis", "assincrono", "assincronos", "aws", "celery",
            "django", "docker", "drf", "flask", "gcp", "github", "javascript",
            "linux", "microsservico", "microsservicos", "nginx", "opencv",
            "postgresql", "python", "redis", "rest", "sql",
        }
    )
    return explicit_project_intent or technical_experience


def _term_overlap_count(text: str, query_terms: set[str]) -> int:
    """Counts query terms without rebuilding a token set for every project query."""
    return sum(1 for term in query_terms if term in text)


def _project_evidence_bonus(
    chunk: ProjectChunk,
    query_terms: set[str],
    *,
    searchable_text: str | None = None,
) -> float:
    path = chunk.path.casefold().replace("\\", "/")
    text = chunk.text
    searchable = searchable_text if searchable_text is not None else text.casefold()
    penalty = 0.0
    if path.startswith(("tests/", "docs/", "staticfiles/", "migrations/")):
        penalty -= 30.0
    if Path(path).name in {"readme.md", "readme.rst", "readme.txt"}:
        penalty -= 18.0

    bonus = 0.0
    if "celery" in query_terms and "celery" in searchable:
        if re.search(
            r"(?:from\s+celery|import\s+celery|Celery\s*\(|@shared_task|"
            r"CELERY_[A-Z_]+|\.delay\s*\()",
            text,
            flags=re.IGNORECASE,
        ):
            bonus += 28.0
    if "redis" in query_terms and "redis" in searchable:
        if re.search(
            r"(?:from\s+redis|import\s+redis|redis://|Redis\s*\(|django_redis|"
            r"REDIS_URL|CELERY_(?:BROKER|RESULT))",
            text,
            flags=re.IGNORECASE,
        ):
            bonus += 28.0
    if query_terms & {"assincrono", "assincrona", "assincronos", "assincronas", "async"} and any(
        marker in searchable
        for marker in ("async", "await", "celery", "shared_task")
    ):
        if re.search(
            r"(?:async\s+def|\bawait\b|\basyncio\b|from\s+celery|@shared_task)",
            text,
            flags=re.IGNORECASE,
        ):
            bonus += 24.0
    if Path(path).name in {"tasks.py", "celery.py", "settings.py", "requirements.txt"}:
        bonus += 4.0
    return bonus + penalty


def _best_excerpt(text: str, query_terms: set[str], limit: int) -> str:
    if len(text) <= limit:
        return text
    paragraphs = [part.strip() for part in re.split(r"\n{2,}", text) if part.strip()]
    ranked = sorted(
        paragraphs,
        key=lambda part: len(_terms(part) & query_terms),
        reverse=True,
    )
    selected: list[str] = []
    used = 0
    for paragraph in ranked:
        if used + len(paragraph) > limit and selected:
            continue
        selected.append(paragraph[: max(0, limit - used)])
        used += len(selected[-1])
        if used >= limit:
            break
    return "\n\n".join(selected).strip()


def _looks_like_project(root: Path) -> bool:
    try:
        for entry in root.iterdir():
            if entry.is_file() and (
                entry.name.casefold() in PROJECT_FILENAMES
                or entry.suffix.casefold() in PROJECT_SUFFIXES
            ):
                return True
        for common in ("src", "app", "backend", "frontend", "tests"):
            folder = root / common
            if folder.is_dir():
                return True
    except OSError:
        return False
    return False


def _build_project_index(root: Path) -> PersonalProject:
    chunks: list[ProjectChunk] = []
    files_indexed = 0
    characters = 0
    for path in sorted(root.rglob("*"), key=lambda current: str(current).casefold()):
        if files_indexed >= MAX_PROJECT_FILES or characters >= MAX_PROJECT_CHARACTERS:
            break
        try:
            relative = path.relative_to(root)
            lowered_parts = {part.casefold() for part in relative.parts[:-1]}
            if lowered_parts & EXCLUDED_PROJECT_DIRS:
                continue
            if any(part.startswith(".") and part != ".github" for part in relative.parts[:-1]):
                continue
            if not path.is_file() or path.is_symlink():
                continue
            if _is_sensitive_project_file(path):
                continue
            name = path.name.casefold()
            if name not in PROJECT_FILENAMES and path.suffix.casefold() not in PROJECT_SUFFIXES:
                continue
            if path.stat().st_size > MAX_PROJECT_FILE_BYTES:
                continue
            text = _redact_project_secrets(_clean_text(_decode_text(path.read_bytes())))
        except (OSError, UnicodeError):
            continue
        if not text:
            continue
        files_indexed += 1
        relative_name = relative.as_posix()
        for piece in _text_chunks(text):
            if characters + len(piece) > MAX_PROJECT_CHARACTERS:
                piece = piece[: MAX_PROJECT_CHARACTERS - characters]
            if not piece:
                break
            chunks.append(ProjectChunk(path=relative_name, text=piece))
            characters += len(piece)
            if characters >= MAX_PROJECT_CHARACTERS:
                break
    if not chunks:
        raise ValueError(
            "Não encontrei arquivos de código ou documentação compatíveis nessa pasta."
        )
    normalized_path = str(root).casefold().encode("utf-8")
    return PersonalProject(
        id=hashlib.sha256(normalized_path).hexdigest()[:16],
        name=root.name,
        root_path=str(root),
        indexed_at=datetime.now(timezone.utc).isoformat(),
        files_indexed=files_indexed,
        overview=_project_code_overview(root.name, files_indexed, chunks),
        chunks=chunks,
    )


def _project_code_overview(
    project_name: str, files_indexed: int, chunks: list[ProjectChunk]
) -> str:
    code_chunks = [
        chunk
        for chunk in chunks
        if Path(chunk.path).suffix.casefold()
        in {
            ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".cs", ".go",
            ".rs", ".php", ".rb", ".kt", ".kts", ".sql", ".graphql",
        }
    ]
    searchable = "\n".join(chunk.text for chunk in code_chunks)
    searchable_with_config = searchable + "\n" + "\n".join(
        chunk.text
        for chunk in chunks
        if Path(chunk.path).name.casefold() in PROJECT_FILENAMES
    )
    technologies = {
        "Celery": r"\bcelery\b",
        "FastAPI": r"\bfastapi\b",
        "Django": r"\bdjango\b",
        "Flask": r"\bflask\b",
        "SQLAlchemy": r"\bsqlalchemy\b",
        "Redis": r"\bredis\b",
        "RabbitMQ": r"\brabbitmq|\bamqp\b",
        "Kafka": r"\bkafka\b",
        "Docker": r"\bdocker(?:file| compose)?\b",
        "React": r"\breact\b",
        "Next.js": r"\bnext(?:\.js)?\b",
        "Vue": r"\bvue\b",
        "Angular": r"\bangular\b",
        "TypeScript": r"\btypescript\b|\.tsx?\b",
        "Node.js": r"\bnode(?:\.js)?\b",
        "Pandas": r"\bpandas\b",
        "NumPy": r"\bnumpy\b",
        "Selenium": r"\bselenium\b",
        "Playwright": r"\bplaywright\b",
        "OpenAI": r"\bopenai\b",
        "PostgreSQL": r"\bpostgres(?:ql)?\b|\bpsycopg\b",
        "MySQL": r"\bmysql\b",
        "MongoDB": r"\bmongodb\b|\bpymongo\b",
        "Pytest": r"\bpytest\b",
    }
    detected = [
        name
        for name, pattern in technologies.items()
        if re.search(pattern, searchable_with_config, flags=re.IGNORECASE)
    ]

    implementation_files = list(
        dict.fromkeys(chunk.path for chunk in code_chunks if "/tests/" not in f"/{chunk.path}")
    )[:35]
    imports: list[str] = []
    symbols: list[str] = []
    routes: list[str] = []
    for line in searchable.splitlines():
        stripped = line.strip()
        if len(stripped) > 220:
            continue
        if re.match(r"^(from\s+\S+\s+import|import\s+\S+|.+\s+from\s+['\"]|"
                    r"(?:const|let|var)\s+.+require\()", stripped):
            imports.append(stripped)
        if re.match(
            r"^(?:async\s+)?def\s+\w+|^class\s+\w+|^(?:export\s+)?(?:async\s+)?"
            r"function\s+\w+|^(?:public\s+|private\s+|protected\s+)?class\s+\w+",
            stripped,
        ):
            symbols.append(stripped)
        if re.search(
            r"@(?:app|router)\.(?:get|post|put|patch|delete)|\b(?:GET|POST|PUT|PATCH|DELETE)\s+/",
            stripped,
            flags=re.IGNORECASE,
        ):
            routes.append(stripped)

    lines = [
        f"Projeto {project_name}: índice produzido pela leitura direta de {files_indexed} arquivos.",
        "Arquivos de implementação encontrados: "
        + (", ".join(implementation_files) if implementation_files else "nenhum reconhecido"),
    ]
    if detected:
        lines.append("Tecnologias com evidência no código/configuração: " + ", ".join(detected))
    if imports:
        lines.append("Imports/dependências observados: " + " | ".join(dict.fromkeys(imports[:35])))
    if symbols:
        lines.append("Classes e funções observadas: " + " | ".join(dict.fromkeys(symbols[:35])))
    if routes:
        lines.append("Rotas/endpoints observados: " + " | ".join(dict.fromkeys(routes[:25])))
    return "\n".join(lines)


def _is_sensitive_project_file(path: Path) -> bool:
    name = path.name.casefold()
    if name.startswith(".env"):
        return True
    if path.suffix.casefold() in {".pem", ".key", ".p12", ".pfx", ".sqlite", ".db"}:
        return True
    return bool(
        re.search(
            r"(^|[._-])(credential|credentials|secret|secrets|id_rsa)([._-]|$)",
            name,
        )
    )


def _redact_project_secrets(text: str) -> str:
    text = re.sub(
        r"-----BEGIN [^-]+PRIVATE KEY-----.*?-----END [^-]+PRIVATE KEY-----",
        "<chave privada removida>",
        text,
        flags=re.DOTALL,
    )
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "<chave removida>", text)
    text = re.sub(r"\bAKIA[A-Z0-9]{16}\b", "<chave removida>", text)
    assignment = re.compile(
        r"(?im)^(\s*[\w.-]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|"
        r"client[_-]?secret)[\w.-]*\s*[:=]\s*)(.+)$"
    )
    return assignment.sub(r"\1<segredo removido>", text)


def _text_chunks(text: str, size: int = 3_500, overlap: int = 300) -> list[str]:
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            newline = text.rfind("\n", start + size // 2, end)
            if newline > start:
                end = newline
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return [chunk for chunk in chunks if chunk]
