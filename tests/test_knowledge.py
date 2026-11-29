from pathlib import Path

from james_partner.knowledge import KnowledgeBase


def test_technical_docs_are_indexed_and_retrieved_in_portuguese(tmp_path: Path) -> None:
    source = tmp_path / "knowledge_sources" / "celery" / "docs"
    source.mkdir(parents=True)
    (source.parent / ".james-version").write_text("abc123", encoding="utf-8")
    (source / "tasks.rst").write_text(
        "Celery Tasks\n============\n\n"
        "Workers consume tasks from queues through a message broker such as Redis. "
        "Tasks should be idempotent when they may be retried.",
        encoding="utf-8",
    )
    knowledge = KnowledgeBase(tmp_path)

    count = knowledge.rebuild()
    context = knowledge.relevant_context(
        "Como funciona uma fila do Celery usando Redis?"
    )

    assert count == 1
    assert "FONTE celery (abc123)" in context
    assert "Workers consume tasks" in context
    assert "prova de experiência pessoal" in context


def test_empty_knowledge_base_returns_no_context(tmp_path: Path) -> None:
    assert KnowledgeBase(tmp_path).relevant_context("Django API") == ""


def test_explicit_stack_names_must_all_match(tmp_path: Path) -> None:
    celery = tmp_path / "knowledge_sources" / "celery"
    redis = tmp_path / "knowledge_sources" / "redis"
    celery.mkdir(parents=True)
    redis.mkdir(parents=True)
    (celery / "broker.rst").write_text(
        "Celery can use Redis as a message broker for task queues. "
        "Workers consume those asynchronous tasks and can retry failed work safely.",
        encoding="utf-8",
    )
    (redis / "api.md").write_text(
        "The Redis REST API accepts an HTTP request and response. "
        "This administration endpoint configures server resources and access policies.",
        encoding="utf-8",
    )
    knowledge = KnowledgeBase(tmp_path)
    knowledge.rebuild()

    hits = knowledge.search("Como o Celery funciona com Redis?")

    assert hits
    assert all("celery" in hit.content.casefold() for hit in hits)
    assert all("redis" in hit.content.casefold() for hit in hits)


def test_cloud_comparison_can_retrieve_each_official_provider(tmp_path: Path) -> None:
    aws = tmp_path / "knowledge_sources" / "aws"
    gcp = tmp_path / "knowledge_sources" / "gcp"
    aws.mkdir(parents=True)
    gcp.mkdir(parents=True)
    (aws / "overview.txt").write_text(
        "AWS cloud architecture uses managed compute, storage, databases, security, "
        "reliability and operational excellence for resilient workloads.",
        encoding="utf-8",
    )
    (gcp / "overview.txt").write_text(
        "GCP cloud architecture uses managed compute, storage, databases, security, "
        "reliability and operational excellence for resilient workloads.",
        encoding="utf-8",
    )
    knowledge = KnowledgeBase(tmp_path)
    knowledge.rebuild()

    hits = knowledge.search("Como comparar arquitetura AWS e GCP?", limit=4)

    assert {hit.source for hit in hits} == {"aws", "gcp"}
