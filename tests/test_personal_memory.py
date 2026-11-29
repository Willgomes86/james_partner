from pathlib import Path

from cryptography.fernet import Fernet

from james_partner.personal_memory import PersonalVault


def test_vault_encrypts_profile_and_restores_it(tmp_path: Path) -> None:
    key = Fernet.generate_key()
    vault = PersonalVault(tmp_path, encryption_key=key)
    vault.update_profile(
        full_name="Willyan Teste",
        professional_title="Desenvolvedor Python",
        salary_target="R$ 12.000",
    )

    encrypted = (tmp_path / "personal.vault").read_bytes()
    assert b"Willyan Teste" not in encrypted

    restored = PersonalVault(tmp_path, encryption_key=key)
    assert restored.profile.full_name == "Willyan Teste"
    assert "Pretensão salarial" in restored.relevant_context("pretensão salarial")


def test_imported_resume_is_locally_searchable(tmp_path: Path) -> None:
    resume = tmp_path / "curriculo.txt"
    resume.write_text(
        "Experiência com Python, FastAPI, OAuth e arquitetura de APIs.",
        encoding="utf-8",
    )
    vault = PersonalVault(tmp_path / "data", encryption_key=Fernet.generate_key())
    document = vault.import_file(resume, kind="currículo")

    context = vault.relevant_context("Qual é minha experiência com FastAPI?")
    assert document.name == "curriculo.txt"
    assert "FastAPI" in context


def test_linkedin_zip_is_read_without_extracting_files(tmp_path: Path) -> None:
    import zipfile

    archive_path = tmp_path / "linkedin.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("Profile.csv", "First Name,Headline\nWillyan,Python Engineer")
    data_dir = tmp_path / "vault"
    vault = PersonalVault(data_dir, encryption_key=Fernet.generate_key())

    vault.import_file(archive_path, kind="LinkedIn")

    assert "Python Engineer" in vault.relevant_context("perfil LinkedIn Python")
    assert not (data_dir / "Profile.csv").exists()


def test_project_code_is_indexed_without_readme(tmp_path: Path) -> None:
    project = tmp_path / "Projeto_XYZ"
    project.mkdir()
    (project / "requirements.txt").write_text("celery\nredis\n", encoding="utf-8")
    (project / "tasks.py").write_text(
        "from celery import shared_task\n\n"
        "@shared_task\n"
        "def processar_relatorio(relatorio_id: int):\n"
        "    return relatorio_id\n",
        encoding="utf-8",
    )
    vault = PersonalVault(tmp_path / "vault", encryption_key=Fernet.generate_key())

    indexed = vault.index_project(project)
    context = vault.relevant_context("Onde eu utilizei Celery?")

    assert indexed.name == "Projeto_XYZ"
    assert indexed.files_indexed == 2
    assert "leitura direta" in indexed.overview
    assert "Celery" in indexed.overview
    assert "PROJETO Projeto_XYZ" in context
    assert "shared_task" in context
    assert "Projeto_XYZ" in vault.relevant_context(
        "Em qual projeto trabalhei com filas assíncronas?"
    )


def test_production_code_outranks_tests_and_documents_for_stack_evidence(
    tmp_path: Path,
) -> None:
    misleading = tmp_path / "Projeto_Apenas_Teste"
    (misleading / "tests").mkdir(parents=True)
    (misleading / "tests" / "test_stack.py").write_text(
        "from celery import shared_task\nREDIS_URL = 'redis://teste'\n",
        encoding="utf-8",
    )
    production = tmp_path / "Projeto_Real"
    production.mkdir()
    (production / "tasks.py").write_text(
        "from celery import shared_task\n\n@shared_task\ndef enviar_lembrete(): pass\n",
        encoding="utf-8",
    )
    (production / "ci.yml").write_text(
        "services:\n  redis:\n    image: redis:7\nenv:\n  REDIS_URL: redis://redis:6379/0\n",
        encoding="utf-8",
    )
    resume = tmp_path / "curriculo.txt"
    resume.write_text("Tenho interesse em Celery e Redis. " * 200, encoding="utf-8")
    vault = PersonalVault(tmp_path / "vault", encryption_key=Fernet.generate_key())
    vault.import_file(resume, kind="currículo")
    vault.index_project(misleading)
    vault.index_project(production)

    celery_context = vault.relevant_context(
        "Em qual projeto você utilizou Celery?", max_characters=1_800
    )
    redis_context = vault.relevant_context(
        "Em qual projeto você utilizou Redis?", max_characters=1_800
    )

    assert "PROJETO Projeto_Real — arquivo tasks.py" in celery_context
    assert "PROJETO Projeto_Real — arquivo ci.yml" in redis_context


def test_project_index_ignores_env_and_redacts_inline_secrets(tmp_path: Path) -> None:
    project = tmp_path / "Seguro"
    project.mkdir()
    (project / ".env").write_text("API_KEY=nao-pode-vazar", encoding="utf-8")
    (project / "client.py").write_text(
        'OPENAI_API_KEY = "sk-abcdefghijklmnopqrstuv"\n'
        "def chamar_api():\n"
        "    return True\n",
        encoding="utf-8",
    )
    vault = PersonalVault(tmp_path / "vault", encryption_key=Fernet.generate_key())

    indexed = vault.index_project(project)
    serialized_index = "\n".join(chunk.text for chunk in indexed.chunks)

    assert "nao-pode-vazar" not in serialized_index
    assert "sk-abcdefghijklmnopqrstuv" not in serialized_index
    assert "<segredo removido>" in serialized_index


def test_face_identities_and_audit_are_encrypted(tmp_path: Path) -> None:
    key = Fernet.generate_key()
    data_dir = tmp_path / "vault"
    vault = PersonalVault(data_dir, encryption_key=key)
    embedding = [0.0] * 128
    embedding[7] = 1.0

    owner = vault.add_identity(
        "Willyan", role="owner", face_embeddings=[embedding]
    )
    vault.log_security_event(
        actor_id="guest-1",
        actor_name="Clara",
        action="owner_private_access",
        outcome="blocked",
        detail="O que o Willyan mais usa no computador?",
    )

    encrypted = (data_dir / "personal.vault").read_bytes()
    assert b"Willyan" not in encrypted
    assert b"Clara" not in encrypted
    restored = PersonalVault(data_dir, encryption_key=key)
    assert restored.owner_identity is not None
    assert restored.owner_identity.id == owner.id
    assert len(restored.owner_identity.face_embeddings[0]) == 128
    assert restored.security_audit[0].outcome == "blocked"


def test_only_one_owner_identity_is_allowed(tmp_path: Path) -> None:
    vault = PersonalVault(tmp_path, encryption_key=Fernet.generate_key())
    embedding = [[1.0] + [0.0] * 127]
    vault.add_identity("Willyan", role="owner", face_embeddings=embedding)

    import pytest

    with pytest.raises(ValueError, match="proprietário"):
        vault.add_identity("Outra pessoa", role="owner", face_embeddings=embedding)
