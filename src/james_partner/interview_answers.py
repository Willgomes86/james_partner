from __future__ import annotations

import re

from james_partner.commands import normalize
from james_partner.technical_catalog import broad_technical_answer


# Fast, version-independent interview answers distilled from the official
# documentation indexed by James. They avoid a slow LLM round-trip on older CPUs.
_EXPERIENCE = re.compile(
    r"\b(minha?|meus?|experiencia|projeto|utilizei|utilizo|utiliza|utilizou|"
    r"utilizar|usei|usou|"
    r"implementei|trabalhei|atuei|atuou|liderei|liderou|orientei|orientou|"
    r"voce ja|onde voce|onde eu)\b"
)


def technical_interview_answer(question: str) -> str | None:
    text = normalize(question)
    if _EXPERIENCE.search(text):
        return None

    has = lambda *terms: all(term in text for term in terms)
    any_of = lambda *terms: any(term in text for term in terms)

    if any_of("microsservico", "micro-servico", "micro servico") and any_of(
        "mapeamento", "mapear", "modelagem", "desenho"
    ):
        return (
            "Eu faria o mapeamento de um microsserviço começando pelo domínio e pela "
            "responsabilidade que ele realmente precisa isolar. Depois identificaria "
            "entradas, saídas, regras de negócio, dados que pertencem ao serviço e "
            "dependências externas. Com isso, definiria o contrato da API ou dos eventos, "
            "incluindo endpoints, payloads, autenticação, erros e versionamento. Por fim, "
            "mapearia observabilidade, resiliência, testes e comunicação com os demais "
            "serviços, evitando dividir o sistema apenas por tabelas ou entidades."
        )

    if has("python", "django"):
        return (
            "Eu explicaria essa combinação assim: Python fornece a linguagem e seu "
            "ecossistema, enquanto o Django estrutura a aplicação web com ORM, "
            "roteamento, middleware, autenticação e administração. Eu separaria o "
            "sistema em apps coesos por domínio, manteria regras de negócio fora das "
            "views e usaria testes, tipagem e análise estática para sustentar a evolução."
        )

    if re.search(r"\bpostgres(?:ql)?\b", text) and any_of(
        "modelagem", "modelar", "otimizacao", "otimizar", "performance", "desempenho"
    ):
        return (
            "Eu começaria a modelagem no PostgreSQL pelas entidades, relacionamentos, "
            "cardinalidade, restrições e normalização, desnormalizando apenas com uma "
            "medição que justifique. Para otimizar, eu analisaria consultas com EXPLAIN "
            "ANALYZE, criaria índices alinhados aos filtros e ordenações, evitaria N+1, "
            "revisaria locks e transações e acompanharia métricas antes e depois."
        )

    broad_answer = broad_technical_answer(text)
    if broad_answer:
        return broad_answer

    if any_of("html", "css") and any_of("javascript", "java script", " js"):
        return (
            "Eu separaria o front-end em três responsabilidades: HTML semântico para a "
            "estrutura e acessibilidade, CSS para apresentação e layout responsivo, e "
            "JavaScript para comportamento e integração com APIs. Eu preservaria a "
            "progressive enhancement, validaria entradas e cuidaria de desempenho, "
            "compatibilidade e estados de carregamento e erro."
        )

    if has("aws", "gcp") or (
        any_of("nuvem", "cloud") and any_of("aws", "gcp", "google cloud")
    ):
        return (
            "Eu trataria AWS e GCP pelos mesmos fundamentos: escolher o serviço gerenciado "
            "mais simples para a carga, automatizar infraestrutura e deploy, aplicar "
            "menor privilégio, observabilidade, backups e controle de custos. Depois eu "
            "mapearia compute, banco, storage, filas e rede para os serviços equivalentes "
            "de cada provedor, evitando acoplamento desnecessário."
        )

    if any_of("visao computacional", "computer vision", "opencv"):
        return (
            "Eu definiria visão computacional como o conjunto de técnicas que extrai "
            "informação de imagens ou vídeo. Eu estruturaria a solução em captura, "
            "pré-processamento, inferência ou detecção, pós-processamento e avaliação. "
            "Com OpenCV, trataria transformações e processamento de imagem; para modelos, "
            "mediria precisão, latência, iluminação e qualidade dos dados reais."
        )

    if any_of("revisao de codigo", "code review", "pull request"):
        return (
            "Eu começaria uma revisão de código entendendo objetivo e escopo do pull "
            "request. Depois verificaria correção, legibilidade, segurança, testes, "
            "impacto em banco e compatibilidade. Eu faria comentários objetivos, explicaria "
            "o motivo e diferenciaria bloqueios de sugestões, usando CI e proteção de "
            "branch para que a qualidade não dependa só da revisão manual."
        )

    if any_of("backlog tecnico", "backlog", "acompanhar entregas", "priorizar demandas"):
        return (
            "Eu organizaria o backlog técnico deixando cada item com problema, impacto, "
            "critério de aceite, dependências e risco claros. Priorizaria por valor, "
            "urgência, risco e esforço, quebraria entregas grandes em incrementos e "
            "acompanharia bloqueios e métricas de fluxo. Também reservaria capacidade "
            "explícita para dívida técnica e incidentes."
        )

    if any_of("profissionais juniores", "profissionais mais juniores", "mentoria", "mentor"):
        return (
            "Eu conduziria a mentoria combinando contexto, autonomia gradual e feedback "
            "frequente. Explicaria o porquê das decisões, usaria pairing e revisão de "
            "código como ferramentas de ensino e proporia tarefas com dificuldade "
            "progressiva. O objetivo seria desenvolver capacidade de decisão, não criar "
            "dependência da pessoa mais sênior."
        )

    if any_of("arquitetura de aplicacoes web", "arquitetura web", "manutencao de aplicacoes"):
        return (
            "Eu desenharia uma aplicação web com responsabilidades claras entre interface, "
            "API, domínio, persistência e integrações. Para manutenção, priorizaria baixo "
            "acoplamento, testes automatizados, observabilidade, migrações seguras e "
            "entregas pequenas. Escalabilidade começaria pela medição dos gargalos, não "
            "pela introdução prematura de complexidade."
        )

    if has("serializer", "model") or has("serializador", "model"):
        return (
            "Eu separaria as responsabilidades assim: o Model representa a estrutura "
            "e a persistência dos dados no domínio; o Serializer transforma esses "
            "objetos em representações como JSON, converte a entrada de volta e aplica "
            "validação. No DRF, um ModelSerializer reduz código repetitivo, mas não "
            "substitui as regras de domínio nem as restrições do banco."
        )

    if has("celery", "redis"):
        return (
            "Eu separaria os papéis: o Celery organiza e executa tarefas assíncronas "
            "nos workers, enquanto o Redis pode atuar como broker da fila e, quando "
            "apropriado, como backend de resultados. A aplicação publica a tarefa e "
            "responde sem bloquear; o worker a consome depois. Eu ainda cuidaria de "
            "idempotência, retries com limite, timeout e monitoramento."
        )

    if any_of("autenticacao", "authentication") and any_of(
        "autorizacao", "authorization"
    ):
        return (
            "Eu diferencio assim: autenticação confirma quem a pessoa é; autorização "
            "decide o que essa identidade pode fazer. Primeiro eu valido a credencial "
            "ou token e obtenho uma identidade; depois aplico permissões por recurso e "
            "ação, sempre com o menor privilégio necessário."
        )

    if has("django", "rest", "framework") and any_of(
        "diferenca", "diferença", "django e", "django do"
    ):
        return (
            "Eu vejo o Django como o framework web completo, com ORM, roteamento, "
            "middleware, autenticação e administração. O Django REST Framework é uma "
            "camada especializada para construir APIs sobre o Django, acrescentando "
            "serializers, views e viewsets, routers, autenticação, permissões, "
            "paginação e uma API navegável."
        )

    if re.search(r"\bapi\b", text) and any_of(
        "requisicao", "request", "chamada http", "chamar uma api"
    ):
        return (
            "Eu explicaria uma requisição de API como um fluxo HTTP: o cliente "
            "escolhe a URL e o método, envia headers e, quando necessário, um corpo "
            "JSON. No servidor, a rota passa por middleware, autenticação, permissões "
            "e validação antes de executar a regra de negócio e acessar o banco. No "
            "fim, a API devolve um status HTTP e uma resposta, normalmente em JSON."
        )

    if re.search(r"\bapi\b", text) and any_of(
        "como e construido",
        "como e construida",
        "como construir",
        "como criar",
        "como e feito uma api",
        "como e feita uma api",
        "desenvolver uma api",
    ):
        return (
            "Eu construiria uma API começando pelo contrato: recursos, endpoints, "
            "métodos HTTP, formatos de entrada e saída e regras de erro. Depois "
            "implementaria autenticação, permissões, validação, serviços de negócio "
            "e persistência. Por fim, acrescentaria testes, documentação OpenAPI, "
            "observabilidade, paginação e versionamento quando o produto exigir."
        )

    if has("api", "rest"):
        return (
            "Eu definiria uma API REST como um contrato de comunicação via HTTP, no "
            "qual recursos são expostos por URLs e manipulados com métodos como GET, "
            "POST, PUT, PATCH e DELETE. Ela usa status HTTP e normalmente JSON, sem "
            "guardar estado da sessão entre requisições. Serve para desacoplar clientes "
            "e servidores, permitindo que evoluam de forma independente."
        )

    if any_of("django rest framework", "drf"):
        return (
            "Eu definiria o Django REST Framework como um toolkit do ecossistema "
            "Django para construir Web APIs. Ele oferece serializers para conversão e "
            "validação de dados, views e viewsets para o fluxo HTTP, routers, "
            "autenticação, permissões, filtros e paginação. Com isso, mantenho as regras "
            "do domínio no Django e exponho contratos de API de forma consistente."
        )

    if re.search(r"\bapi\b", text):
        return (
            "Eu definiria uma API como um contrato de comunicação entre sistemas. Ela "
            "estabelece quais operações estão disponíveis, quais dados entram e saem e "
            "como erros e autenticação são tratados. Na prática, isso permite que uma "
            "interface, aplicativo ou outro serviço use uma funcionalidade sem precisar "
            "conhecer a implementação interna."
        )

    if re.search(r"\bcelery\b", text):
        return (
            "Eu definiria o Celery como uma fila distribuída de tarefas para executar "
            "trabalho fora do ciclo da requisição. A aplicação publica uma tarefa em um "
            "broker, workers a consomem e processam em segundo plano. É útil para e-mails, "
            "integrações, relatórios e rotinas demoradas, com retries, agendamento e "
            "monitoramento."
        )

    if re.search(r"\bredis\b", text):
        return (
            "Eu definiria o Redis como um armazenamento de estruturas de dados em "
            "memória, otimizado para baixa latência. Eu o usaria para cache, sessões, "
            "rate limiting, locks e filas, dependendo do caso. Por trabalhar "
            "principalmente em memória, ele é muito rápido, mas exige decisões claras "
            "sobre expiração, persistência e consistência."
        )

    if re.search(r"\bpython\b", text):
        return (
            "Eu definiria Python como uma linguagem de alto nível, multiparadigma e com "
            "tipagem dinâmica, valorizada pela legibilidade e pelo ecossistema. Em código "
            "de produção, eu complementaria essa flexibilidade com type hints, testes, "
            "ambiente isolado, lint e tratamento explícito de erros e recursos."
        )

    if re.search(r"\bpostgres(?:ql)?\b", text):
        return (
            "Eu definiria PostgreSQL como um banco relacional transacional, com forte "
            "aderência a SQL e recursos como constraints, índices, transações, JSONB e "
            "extensões. Eu o escolheria quando integridade e consultas relacionais são "
            "centrais, modelando restrições no banco e validando desempenho com planos "
            "de execução e métricas."
        )

    if re.search(r"\bhtml\b", text):
        return (
            "Eu definiria HTML como a linguagem que dá estrutura e significado ao conteúdo "
            "da página. Eu usaria elementos semânticos, hierarquia correta de títulos, "
            "labels e atributos acessíveis, deixando apresentação para o CSS e comportamento "
            "para o JavaScript."
        )

    if re.search(r"\bcss\b", text):
        return (
            "Eu definiria CSS como a camada de apresentação da interface. Eu organizaria "
            "a cascata com regras previsíveis, componentes reutilizáveis e variáveis, "
            "usando Flexbox e Grid para layouts responsivos e testando contraste, foco, "
            "zoom e diferentes tamanhos de tela."
        )

    if re.search(r"\b(?:aws|gcp)\b", text) or any_of("computacao em nuvem", "cloud"):
        return (
            "Eu definiria computação em nuvem como o uso sob demanda de compute, storage, "
            "banco, rede e serviços gerenciados. Eu projetaria pensando em segurança por "
            "padrão, automação, observabilidade, disponibilidade, recuperação de falhas e "
            "custos, escolhendo cada serviço pela necessidade real da aplicação."
        )

    if re.search(r"\bdjango\b", text):
        return (
            "Eu definiria o Django como um framework web completo em Python. Ele reúne "
            "ORM, roteamento, templates, middleware, autenticação, segurança e painel "
            "administrativo. Essa abordagem reduz trabalho repetitivo e me permite "
            "concentrar as regras de negócio em uma arquitetura organizada e testável."
        )

    if any_of("javascript", "java script") or re.search(r"\bjs\b", text):
        return (
            "Eu definiria JavaScript como uma linguagem de programação usada tanto no "
            "navegador quanto no servidor. No front-end ela manipula a interface e o DOM; "
            "com Node.js também implementa serviços. Seu modelo de event loop, promises "
            "e async/await é central para lidar com operações de entrada e saída sem "
            "bloquear a aplicação."
        )

    if any_of("idempotencia", "idempotente"):
        return (
            "Eu definiria idempotência como a propriedade de repetir a mesma operação "
            "sem produzir efeitos adicionais depois da primeira execução bem-sucedida. "
            "Em APIs e tarefas assíncronas, eu aplicaria chaves de idempotência, "
            "restrições únicas ou registro de processamento para tornar retries seguros."
        )

    if any_of("serializer", "serializador"):
        return (
            "Eu definiria um serializer no DRF como a camada que converte objetos e "
            "tipos complexos para dados transportáveis, como JSON, e também valida e "
            "converte a entrada recebida. Eu deixaria nele a validação do contrato da "
            "API, sem misturar regras de domínio que pertencem aos serviços ou modelos."
        )

    if re.search(r"\bviewsets?\b", text):
        return (
            "Eu definiria um ViewSet no DRF como uma classe que agrupa ações relacionadas "
            "a um recurso, como listar, criar, consultar, atualizar e remover. Com um "
            "router, essas ações são mapeadas para URLs e métodos HTTP, reduzindo código "
            "repetitivo sem impedir customizações quando a regra exige."
        )

    if any_of("metodos http", "métodos http", "verbos http"):
        return (
            "Eu resumiria os principais métodos HTTP assim: GET consulta, POST cria ou "
            "dispara um processamento, PUT substitui um recurso, PATCH altera parte dele "
            "e DELETE remove. Também considero semântica, idempotência, autenticação e "
            "os status de resposta, não apenas o nome do método."
        )

    if re.search(r"\borm\b", text):
        return (
            "Eu definiria um ORM como a camada que mapeia tabelas e relacionamentos do "
            "banco para objetos da linguagem. No Django, ele permite consultar e alterar "
            "dados com QuerySets e Models, mantendo transações, índices e análise das "
            "consultas como preocupações explícitas."
        )

    if any_of("cache", "caching"):
        return (
            "Eu definiria cache como o armazenamento temporário de um resultado para "
            "evitar trabalho repetido e reduzir latência. Eu escolheria uma chave estável, "
            "TTL e estratégia de invalidação antes de implementar, porque dado rápido e "
            "desatualizado pode ser pior que consultar a fonte original."
        )

    return None
