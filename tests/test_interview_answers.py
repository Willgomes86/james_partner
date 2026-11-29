import pytest

from james_partner.interview_answers import technical_interview_answer


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Defina uma API REST", "contrato de comunicação via HTTP"),
        ("Como é construída uma API?", "começando pelo contrato"),
        ("Como é feita uma requisição de API?", "um fluxo HTTP"),
        ("Como o Celery trabalha com Redis?", "Celery organiza e executa"),
        ("Qual a diferença entre serializer e model?", "Model representa"),
        ("O que é Django REST Framework?", "toolkit do ecossistema Django"),
        ("Explique JavaScript", "event loop"),
        ("Explique Python e Django", "apps coesos por domínio"),
        ("Como modelar e otimizar um banco PostgreSQL?", "EXPLAIN ANALYZE"),
        ("Como integrar HTML, CSS e JavaScript?", "HTML semântico"),
        ("Fale sobre AWS e GCP", "mesmos fundamentos"),
        ("Defina visão computacional com OpenCV", "pré-processamento"),
        ("Como você faz revisão de código em um pull request?", "CI e proteção"),
        ("Como você organiza um backlog técnico?", "critério de aceite"),
        ("Como você orientaria profissionais juniores?", "autonomia gradual"),
        ("Como manter uma arquitetura de aplicações web?", "baixo acoplamento"),
    ],
)
def test_core_interview_questions_have_fast_local_answers(
    question: str, expected: str
) -> None:
    answer = technical_interview_answer(question)

    assert answer is not None
    assert expected in answer
    assert answer.startswith("Eu ")


@pytest.mark.parametrize(
    "question",
    [
        "Onde eu utilizei Celery?",
        "Qual é a minha experiência com AWS?",
        "Você já trabalhou com PostgreSQL?",
        "Em qual projeto você orientou profissionais juniores?",
    ],
)
def test_personal_experience_is_never_invented_by_fast_answer(question: str) -> None:
    assert technical_interview_answer(question) is None


def test_unmapped_question_uses_local_model_fallback() -> None:
    assert technical_interview_answer("Como organizar uma retrospectiva?") is None


def test_microservice_mapping_has_a_fast_grounded_conceptual_answer() -> None:
    answer = technical_interview_answer(
        "Como é feito o mapeamento de um microsserviço?"
    )

    assert answer is not None
    assert "domínio" in answer
    assert "contrato da API" in answer


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("O que é RBAC?", "baseado em papéis"),
        ("Como você analisa uma lentidão na consulta do banco?", "EXPLAIN ANALYZE"),
        ("O que é o problema N+1?", "select_related"),
        ("Explique transações e ACID", "atomicidade"),
        ("O que é JWT?", "access tokens curtos"),
        ("Como funciona OAuth 2?", "Authorization Code com PKCE"),
        ("O que é CORS?", "preflight OPTIONS"),
        ("Como evitar CSRF?", "cookies SameSite"),
        ("Como evitar XSS?", "escape contextual"),
        ("Como evitar SQL injection?", "consultas parametrizadas"),
        ("O que é Docker?", "builds em múltiplos estágios"),
        ("O que é Kubernetes?", "Deployments"),
        ("Como estruturar CI/CD?", "artefato aprovado"),
        ("Compare teste unitário, integração e E2E", "unitários validam"),
        ("Como usar pytest e fixtures?", "parametrização"),
        ("Explique SOLID", "responsabilidade única"),
        ("O que é DDD?", "bounded contexts"),
        ("Explique Clean Architecture", "portas e adaptadores"),
        ("O que é Kafka?", "logs particionados"),
        ("O que é RabbitMQ?", "exchanges"),
        ("O que é GraphQL?", "schema tipado"),
        ("Como implementar webhooks?", "idempotência"),
        ("Como funciona rate limiting?", "token bucket"),
        ("O que é observabilidade?", "logs estruturados"),
        ("Compare processamento síncrono e assíncrono", "quem chama espera"),
        ("Compare threads e processos", "GIL"),
        ("O que é complexidade Big O?", "O(log n)"),
        ("O que é FastAPI?", "Starlette"),
        ("O que é TypeScript?", "sistema estático de tipos"),
        ("O que é React?", "componentes e estado"),
        ("O que é Node.js?", "event loop"),
    ],
)
def test_broad_technical_catalog_answers_without_model(
    question: str, expected: str
) -> None:
    answer = technical_interview_answer(question)

    assert answer is not None
    assert expected in answer
    assert answer.startswith("Eu ")
