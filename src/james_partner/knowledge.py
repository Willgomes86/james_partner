from __future__ import annotations

import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


SUPPORTED_SUFFIXES = {".md", ".markdown", ".rst", ".sgml", ".txt", ".xml"}
SKIP_PARTS = {".git", "_build", "node_modules", "translations", "locale"}

TERM_ALIASES = {
    "arquitetura": {"architecture", "design", "scalability", "availability"},
    "aws": {"aws", "amazon", "cloud", "lambda", "rds", "s3"},
    "backlog": {"backlog", "issue", "project", "milestone", "priority"},
    "banco": {"database", "sql", "query", "index", "transaction"},
    "api": {"api", "rest", "http", "endpoint", "request", "response"},
    "apis": {"api", "rest", "http", "endpoint", "request", "response"},
    "autenticacao": {"authentication", "authorization", "auth", "token", "permission"},
    "autorizacao": {"authorization", "permission", "role", "access", "rbac"},
    "cache": {"cache", "caching", "redis"},
    "celery": {"celery", "task", "worker", "broker", "queue"},
    "django": {"django", "model", "view", "middleware", "orm"},
    "docker": {"docker", "container", "image", "dockerfile", "compose"},
    "css": {"css", "style", "layout", "cascade", "selector"},
    "fila": {"queue", "broker", "celery", "worker", "task"},
    "filas": {"queue", "broker", "celery", "worker", "task"},
    "gcp": {"gcp", "google", "cloud", "compute", "storage"},
    "github": {"github", "pull", "request", "review", "repository"},
    "git": {"git", "commit", "branch", "merge", "rebase"},
    "html": {"html", "semantic", "element", "document", "accessibility"},
    "javascript": {"javascript", "js", "promise", "async", "function"},
    "kubernetes": {"kubernetes", "k8s", "pod", "deployment", "service"},
    "lentidao": {"performance", "slow", "query", "explain", "index"},
    "modelagem": {"modeling", "schema", "normalization", "relationship"},
    "modelar": {"modeling", "schema", "normalization", "relationship"},
    "nuvem": {"cloud", "aws", "gcp", "scalability", "availability"},
    "opencv": {"opencv", "vision", "image", "detection", "dnn"},
    "otimizacao": {"optimization", "performance", "index", "explain", "query"},
    "otimizar": {"optimization", "performance", "index", "explain", "query"},
    "postgres": {"postgres", "postgresql", "sql", "query", "index"},
    "postgresql": {"postgresql", "postgres", "sql", "query", "index"},
    "python": {"python", "asyncio", "generator", "decorator", "typing"},
    "pytest": {"pytest", "fixture", "parametrize", "testing", "mock"},
    "rbac": {"rbac", "role", "permission", "authorization", "access"},
    "react": {"react", "component", "hook", "state", "effect"},
    "revisao": {"review", "pull", "request", "diff", "approval"},
    "permissao": {"permission", "authorization", "access"},
    "redis": {"redis", "cache", "key", "expiration", "pubsub"},
    "serializer": {"serializer", "serialization", "validation", "drf"},
    "serializador": {"serializer", "serialization", "validation", "drf"},
    "viewset": {"viewset", "router", "drf", "view"},
    "visao": {"vision", "opencv", "image", "detection", "classification"},
    "fastapi": {"fastapi", "pydantic", "starlette", "dependency", "openapi"},
    "node": {"node", "nodejs", "event", "stream", "async"},
    "nodejs": {"node", "nodejs", "event", "stream", "async"},
    "seguranca": {"security", "owasp", "authentication", "authorization", "secure"},
    "typescript": {"typescript", "type", "interface", "generic", "narrowing"},
}

STOP_WORDS = {
    "a",
    "as",
    "com",
    "como",
    "da",
    "das",
    "de",
    "do",
    "dos",
    "e",
    "em",
    "entre",
    "funciona",
    "o",
    "os",
    "para",
    "por",
    "qual",
    "que",
    "uma",
    "usando",
}

# When the user names a stack or API concept explicitly, keep that term exact.
# This prevents a broad synonym such as "request" from making an unrelated
# Redis administration page outrank the requested Django/REST documentation.
ANCHOR_TERMS = {
    "api",
    "aws",
    "celery",
    "docker",
    "django",
    "drf",
    "css",
    "framework",
    "fastapi",
    "git",
    "javascript",
    "kubernetes",
    "gcp",
    "github",
    "html",
    "model",
    "openapi",
    "opencv",
    "postgres",
    "postgresql",
    "python",
    "pytest",
    "rbac",
    "react",
    "redis",
    "rest",
    "serializer",
    "typescript",
    "viewset",
}


@dataclass(frozen=True, slots=True)
class KnowledgeHit:
    source: str
    version: str
    path: str
    title: str
    content: str
    score: float


class KnowledgeBase:
    """Public technical documentation indexed locally with SQLite FTS5."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.sources_dir = self.data_dir / "knowledge_sources"
        self.path = self.data_dir / "knowledge.sqlite"

    @property
    def available(self) -> bool:
        if not self.path.exists():
            return False
        try:
            with closing(self._connect()) as connection:
                row = connection.execute("SELECT count(*) FROM chunks").fetchone()
            return bool(row and row[0])
        except sqlite3.Error:
            return False

    def rebuild(self) -> int:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        if temporary.exists():
            temporary.unlink()
        with closing(sqlite3.connect(temporary)) as connection:
            connection.execute(
                "CREATE VIRTUAL TABLE chunks USING fts5("
                "source UNINDEXED, version UNINDEXED, path UNINDEXED, title, content, "
                "tokenize='unicode61 remove_diacritics 2')"
            )
            count = 0
            for source_dir in sorted(self.sources_dir.iterdir()) if self.sources_dir.exists() else ():
                if not source_dir.is_dir():
                    continue
                version = _source_version(source_dir)
                for path in _documentation_files(source_dir):
                    try:
                        text = path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    relative = path.relative_to(source_dir).as_posix()
                    title = _document_title(text, path.stem)
                    for chunk in _chunks(_clean_markup(text)):
                        connection.execute(
                            "INSERT INTO chunks(source, version, path, title, content) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (source_dir.name, version, relative, title, chunk),
                        )
                        count += 1
            connection.commit()
        temporary.replace(self.path)
        return count

    def search(self, query: str, *, limit: int = 6) -> list[KnowledgeHit]:
        if not self.available:
            return []
        groups = _search_groups(query)
        if not groups:
            return []
        expression = " AND ".join(
            "(" + " OR ".join(f'"{term}"' for term in group) + ")"
            for group in groups[:6]
        )
        try:
            with closing(self._connect()) as connection:
                rows = connection.execute(
                    "SELECT source, version, path, title, content, bm25(chunks, 0, 0, 0, 2, 1) "
                    "FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?",
                    (expression, max(40, limit * 12)),
                ).fetchall()
        except sqlite3.Error:
            return []
        hits = [KnowledgeHit(*row) for row in rows]
        hits.sort(key=lambda hit: _quality_rank(hit, query), reverse=True)
        selected: list[KnowledgeHit] = []
        seen_paths: set[tuple[str, str]] = set()
        for hit in hits:
            key = (hit.source, hit.path)
            if key in seen_paths:
                continue
            seen_paths.add(key)
            selected.append(hit)
            if len(selected) >= max(1, limit):
                break
        return selected

    def relevant_context(
        self, query: str, *, max_characters: int = 8_000
    ) -> str:
        blocks = [
            "DOCUMENTAÇÃO TÉCNICA LOCAL. Use-a para explicar conceitos, mas nunca "
            "como prova de experiência pessoal do usuário:"
        ]
        used = len(blocks[0])
        for hit in self.search(query, limit=8):
            label = f"FONTE {hit.source} ({hit.version}) — {hit.title} — {hit.path}:"
            available = max_characters - used - len(label) - 2
            if available < 200:
                break
            excerpt = hit.content[: min(900, available)].strip()
            block = f"{label}\n{excerpt}"
            blocks.append(block)
            used += len(block)
        return "\n\n".join(blocks) if len(blocks) > 1 else ""

    def stats(self) -> dict[str, int]:
        if not self.available:
            return {"chunks": 0, "sources": 0}
        with closing(self._connect()) as connection:
            chunks = int(connection.execute("SELECT count(*) FROM chunks").fetchone()[0])
            sources = int(
                connection.execute("SELECT count(DISTINCT source) FROM chunks").fetchone()[0]
            )
        return {"chunks": chunks, "sources": sources}

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)


def _documentation_files(root: Path):
    for path in sorted(root.rglob("*"), key=lambda current: str(current).casefold()):
        if not path.is_file() or path.suffix.casefold() not in SUPPORTED_SUFFIXES:
            continue
        relative_parts = {part.casefold() for part in path.relative_to(root).parts[:-1]}
        if relative_parts & SKIP_PARTS:
            continue
        if path.stat().st_size > 2 * 1024 * 1024:
            continue
        yield path


def _source_version(root: Path) -> str:
    marker = root / ".james-version"
    if marker.exists():
        return marker.read_text(encoding="utf-8", errors="replace").strip()[:40]
    return "snapshot-local"


def _document_title(text: str, fallback: str) -> str:
    lines = text.splitlines()[:120]
    for line in lines:
        heading = re.match(r"^\s*#{1,4}\s+(.+?)\s*#*\s*$", line)
        if heading:
            return heading.group(1).strip()[:140]
    for index, line in enumerate(lines[:-1]):
        stripped = line.strip()
        if 3 <= len(stripped) <= 140 and re.fullmatch(r"[=~-]{3,}", lines[index + 1].strip()):
            return stripped
    return fallback.replace("_", " ").strip().title()


def _clean_markup(text: str) -> str:
    text = re.sub(r"\A---\s*\n.*?\n---\s*(?:\n|\Z)", " ", text, flags=re.DOTALL)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\{[%{].*?[%}]\}", " ", text, flags=re.DOTALL)
    text = re.sub(r"(?m)^\.\. (?:image|figure|include|toctree)::.*$", " ", text)
    text = re.sub(r"(?m)^\s*\[[^]]+]\s*:\s*\S+.*$", " ", text)
    text = re.sub(r"\[([^]]+)]\([^)]+\)", r"\1", text)
    text = re.sub(r"(?m)^\s*[:|+-]{3,}\s*$", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _chunks(text: str, *, size: int = 2_400, overlap: int = 240):
    if not text:
        return
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            boundary = max(text.rfind("\n\n", start + size // 2, end), text.rfind("\n", start + size // 2, end))
            if boundary > start:
                end = boundary
        chunk = text[start:end].strip()
        if len(chunk) >= 80:
            yield chunk
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)


def _search_terms(text: str) -> set[str]:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(char for char in decomposed if not unicodedata.combining(char))
    base = {
        token
        for token in re.findall(r"[a-z0-9][a-z0-9_.+-]+", normalized)
        if len(token) >= 3
    }
    expanded = set(base)
    for term in base:
        expanded.update(TERM_ALIASES.get(term, ()))
    return expanded


def _search_groups(text: str) -> list[list[str]]:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    tokens = [
        token
        for token in re.findall(r"[a-z0-9][a-z0-9_.+-]+", normalized)
        if len(token) >= 3 and token not in STOP_WORDS
    ]
    alias_values = {value for values in TERM_ALIASES.values() for value in values}
    groups: list[list[str]] = []
    topical_terms: set[str] = set()
    seen_anchors: set[str] = set()
    for token in tokens:
        if token in ANCHOR_TERMS:
            if token not in seen_anchors:
                seen_anchors.add(token)
                groups.append([token])
        elif token in alias_values:
            topical_terms.add(token)
        elif token in TERM_ALIASES:
            topical_terms.update(TERM_ALIASES[token])
    if {"aws", "gcp"}.issubset(seen_anchors):
        groups = [group for group in groups if group[0] not in {"aws", "gcp"}]
        groups.append(["aws", "gcp"])
    if topical_terms:
        groups.append(sorted(topical_terms))
    if groups:
        return groups
    fallback = sorted(_search_terms(text))[:12]
    return [fallback] if fallback else []


def _quality_rank(hit: KnowledgeHit, query: str) -> float:
    normalized_query = unicodedata.normalize("NFKD", query.casefold())
    normalized_query = "".join(
        character
        for character in normalized_query
        if not unicodedata.combining(character)
    )
    query_terms = {
        token
        for token in re.findall(r"[a-z0-9][a-z0-9_.+-]+", normalized_query)
        if token in ANCHOR_TERMS
    }
    path = hit.path.casefold()
    source = hit.source.casefold()
    rank = -hit.score
    rank += sum(8 for term in query_terms if term in path)
    rank += sum(3 for term in query_terms if term in source)
    if query_terms & {"aws", "gcp"}:
        if source in {"aws", "gcp"}:
            rank += 18
        else:
            rank -= 8
    if query_terms & {"api", "rest"}:
        if source in {"django-rest-framework", "openapi"}:
            rank += 10
        elif source == "redis":
            rank -= 12
    if query_terms and query_terms <= {"api", "rest"}:
        if path in {"docs/index.md", "readme.md"}:
            rank += 15
        elif "requests-and-responses" in path:
            rank += 10
        if "toolkit for building web apis" in hit.content.casefold():
            rank += 30
    if any(
        part in path
        for part in (
            "changelog",
            "community/",
            "history/",
            "internals/",
            "release",
            "spelling",
            "third-party",
            "whatsnew",
        )
    ):
        rank -= 12
    if any(
        part in path
        for part in (
            "api-guide/",
            "getting-started/",
            "glossary",
            "introduction",
            "tutorial/",
        )
    ):
        rank += 3
    return rank
