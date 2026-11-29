from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IdentityClaims:
    subject: str
    name: str
    role: str
    scopes: frozenset[str]
    face_verified: bool
    issued_at: float
    expires_at: float

    @classmethod
    def unknown(cls, *, lifetime_seconds: int = 90) -> "IdentityClaims":
        now = time.monotonic()
        return cls(
            subject="unknown",
            name="Pessoa não identificada",
            role="anonymous",
            scopes=frozenset({"assistant:general"}),
            face_verified=False,
            issued_at=now,
            expires_at=now + lifetime_seconds,
        )

    @classmethod
    def verified(
        cls,
        *,
        subject: str,
        name: str,
        role: str,
        lifetime_seconds: int,
    ) -> "IdentityClaims":
        now = time.monotonic()
        scopes = (
            {
                "assistant:general",
                "owner_private:read",
                "people:*:read",
                "audit:*:read",
                "memory:manage",
            }
            if role == "owner"
            else {"assistant:general", f"profile:{subject}:read"}
        )
        return cls(
            subject=subject,
            name=name,
            role=role,
            scopes=frozenset(scopes),
            face_verified=True,
            issued_at=now,
            expires_at=now + lifetime_seconds,
        )

    def allows(self, scope: str) -> bool:
        return scope in self.scopes

    def expired(self, *, now: float | None = None) -> bool:
        instant = time.monotonic() if now is None else now
        return instant >= self.expires_at


class AccessPolicy:
    _PRIVATE_RESOURCE = re.compile(
        r"\b(curriculo|salario|pretensao|linkedin|projetos?|arquivos?|historico|"
        r"memoria|dados pessoais|informacoes pessoais|usa no computador|faz no computador|"
        r"habitos?|senhas?|credenciais?)\b"
    )
    _OWNER_REFERENCE = re.compile(
        r"\b(willyan|proprietario|dono|dono do computador|perfil do dono|dele)\b"
    )
    _EXPERIENCE_REQUEST = re.compile(
        r"(?:\b(?:onde|em qual|qual)\b.*\b(?:projeto|utiliz\w*|us\w*|"
        r"implement\w*|trabalh\w*|aplic\w*)\b|"
        r"\b(?:minha|sua)\s+experiencia\b|\bvoce\s+ja\s+(?:utiliz\w*|"
        r"trabalh\w*|implement\w*))"
    )

    @classmethod
    def requests_owner_private_data(
        cls, question: str, claims: IdentityClaims, *, owner_name: str = "Willyan"
    ) -> bool:
        if claims.role == "owner":
            return False
        normalized = _normalize(question)
        owner_terms = {_normalize(owner_name), "willyan"}
        explicitly_owner = any(
            term and re.search(rf"\b{re.escape(term)}\b", normalized)
            for term in owner_terms
        ) or bool(cls._OWNER_REFERENCE.search(normalized))
        direct_private_command = bool(
            re.search(r"\b(abra|mostre|acesse|leia|revele)\b.*\b(memoria|dados|historico|arquivos)\b", normalized)
        )
        owner_experience = bool(cls._EXPERIENCE_REQUEST.search(normalized))
        # Privacy is deny-by-default for non-owners: any request that explicitly
        # targets the owner is blocked, not only questions matching a finite list
        # of sensitive nouns. This prevents wording changes from bypassing RAG.
        return explicitly_owner or direct_private_command or owner_experience

    @staticmethod
    def denial_message(claims: IdentityClaims, *, owner_name: str = "Willyan") -> str:
        greeting = "" if claims.role == "anonymous" else f"{claims.name}, "
        return (
            f"{greeting}essa informação pertence ao perfil privado do {owner_name} "
            "e não pode ser fornecida sem a autorização dele."
        )


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return re.sub(r"\s+", " ", without_accents).strip()
