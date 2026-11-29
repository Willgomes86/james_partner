from __future__ import annotations

import re


# Broad, version-independent foundations for common technical interviews. These
# answers are intentionally conceptual; questions about the owner's experience
# are filtered before this catalog is consulted.
_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\brbac\b|controle de acesso baseado em (?:papeis|funcoes)"),
        "Eu definiria RBAC como controle de acesso baseado em papéis. Em vez de "
        "atribuir permissões diretamente a cada pessoa, eu associo permissões a papéis, "
        "como administrador, atendente ou auditor, e vinculo os usuários a esses papéis. "
        "Eu aplicaria menor privilégio, separação de responsabilidades e validação da "
        "permissão no backend para cada recurso e ação.",
    ),
    (
        re.compile(
            r"(?:lentidao|lenta|demorada).{0,40}(?:consulta|query|banco)|"
            r"(?:consulta|query).{0,40}(?:lentidao|lenta|demorada)"
        ),
        "Eu analisaria uma consulta lenta começando por reproduzir o problema e medir "
        "tempo, volume e frequência. Depois usaria EXPLAIN ANALYZE para verificar plano "
        "de execução, leituras, joins e estimativas; revisaria índices, filtros, ordenação "
        "e possíveis N+1. Também verificaria locks, contenção, estatísticas, pool de "
        "conexões e recursos do servidor, comparando as métricas antes e depois da mudança.",
    ),
    (
        re.compile(r"\bn\s*\+\s*1\b|problema n mais 1"),
        "Eu definiria N+1 como o problema em que uma consulta busca a lista principal e "
        "depois dispara outra consulta para cada item. Eu confirmaria isso pelo log ou "
        "profiler SQL e resolveria carregando os relacionamentos em lote, por exemplo com "
        "select_related ou prefetch_related no Django, sempre medindo quantidade de queries.",
    ),
    (
        re.compile(r"\b(?:acid|transacoes?|transaction)\b"),
        "Eu explicaria uma transação pelas propriedades ACID: atomicidade garante tudo ou "
        "nada; consistência preserva regras; isolamento controla interferência concorrente; "
        "e durabilidade mantém o commit após falhas. Eu manteria transações curtas, trataria "
        "locks e escolheria o nível de isolamento conforme o risco de concorrência.",
    ),
    (
        re.compile(r"\b(?:indices|indice|index).{0,30}(?:banco|sql|consulta|query)\b"),
        "Eu definiria um índice de banco como uma estrutura auxiliar que acelera buscas e "
        "ordenações, ao custo de espaço e de trabalho adicional nas escritas. Eu criaria "
        "índices alinhados aos filtros, joins e ordenações reais, avaliaria índices compostos "
        "pela ordem das colunas e confirmaria o uso pelo plano de execução.",
    ),
    (
        re.compile(r"\b(?:inner|left|right|full)?\s*join\b|\bjoins?\s+sql\b"),
        "Eu explicaria JOIN como a combinação de linhas relacionadas entre tabelas. INNER "
        "JOIN mantém apenas correspondências; LEFT JOIN preserva todas as linhas da esquerda; "
        "e FULL JOIN preserva ambos os lados. Eu escolheria pelo resultado esperado e "
        "validaria cardinalidade, chaves, duplicações e índices nas colunas de junção.",
    ),
    (
        re.compile(r"\bnormaliza(?:cao|r).{0,25}(?:banco|dados|tabela)\b"),
        "Eu normalizaria o banco para reduzir redundância e anomalias: valores atômicos na "
        "primeira forma normal, dependência da chave inteira na segunda e ausência de "
        "dependências transitivas na terceira. Eu só desnormalizaria depois de medir um "
        "gargalo e documentaria como manter a consistência dos dados duplicados.",
    ),
    (
        re.compile(r"\b(?:jwt|json web token)\b"),
        "Eu definiria JWT como um formato compacto e assinado de claims. O servidor valida "
        "assinatura, emissor, audiência e expiração; o conteúdo não é secreto só por estar "
        "codificado. Eu usaria access tokens curtos, rotação segura de refresh tokens, TLS "
        "e revogação quando o risco exigir, evitando dados sensíveis no payload.",
    ),
    (
        re.compile(r"\b(?:oauth|oauth2|oauth 2)\b"),
        "Eu definiria OAuth 2 como um framework de autorização delegada. Para aplicações "
        "modernas, eu preferiria Authorization Code com PKCE, validaria redirect URI, state, "
        "issuer, audience e scopes. OAuth não autentica sozinho; quando preciso de identidade, "
        "uso OpenID Connect sobre esse fluxo.",
    ),
    (
        re.compile(r"\bcors\b"),
        "Eu definiria CORS como a política do navegador que controla quais origens podem "
        "acessar uma resposta. O servidor declara origens, métodos e headers permitidos e, "
        "em alguns casos, responde ao preflight OPTIONS. Eu evitaria origem curinga com "
        "credenciais e lembraria que CORS não substitui autenticação nem autorização.",
    ),
    (
        re.compile(r"\bcsrf\b|cross site request forgery"),
        "Eu definiria CSRF como a indução do navegador autenticado a enviar uma ação não "
        "desejada. Eu mitigaria com token CSRF, cookies SameSite, validação de Origin ou "
        "Referer e métodos seguros para leitura. O risco é especialmente relevante quando "
        "a autenticação é enviada automaticamente por cookie.",
    ),
    (
        re.compile(r"\bxss\b|cross site scripting"),
        "Eu definiria XSS como a execução de conteúdo controlado pelo atacante no navegador "
        "da vítima. Eu mitigaria com escape contextual na saída, templates seguros, "
        "sanitização quando HTML for permitido, Content Security Policy e evitando APIs "
        "perigosas como innerHTML com dados não confiáveis.",
    ),
    (
        re.compile(r"sql injection|injecao de sql"),
        "Eu evitaria SQL injection usando consultas parametrizadas ou ORM, nunca concatenando "
        "entrada do usuário no comando SQL. Também aplicaria validação, menor privilégio na "
        "conta do banco, tratamento seguro de erros e testes. Escape manual não seria minha "
        "barreira principal.",
    ),
    (
        re.compile(r"\b(?:docker|container|containerizacao)\b"),
        "Eu definiria Docker como uma forma de empacotar aplicação e dependências em imagens "
        "reproduzíveis executadas como contêineres isolados. Eu usaria builds em múltiplos "
        "estágios, imagem mínima, usuário sem privilégio, configuração por ambiente, health "
        "check e volumes apenas para dados persistentes, sem colocar segredos na imagem.",
    ),
    (
        re.compile(r"\b(?:kubernetes|k8s)\b"),
        "Eu definiria Kubernetes como um orquestrador de contêineres. Pods executam as cargas, "
        "Deployments controlam réplicas e atualizações, Services fornecem descoberta e rede e "
        "ConfigMaps ou Secrets entregam configuração. Eu adicionaria probes, requests e limits, "
        "autoscaling, políticas de segurança e observabilidade antes de operar em produção.",
    ),
    (
        re.compile(r"\bci\s*/?\s*cd\b|integracao continua|entrega continua"),
        "Eu estruturaria CI/CD para validar cada mudança com lint, testes, análise de segurança "
        "e build reproduzível. O artefato aprovado avançaria entre ambientes sem ser recompilado, "
        "com migrações seguras, aprovação quando necessária, deploy gradual, observabilidade e "
        "rollback. Segredos ficariam no gerenciador do ambiente, não no repositório.",
    ),
    (
        re.compile(r"\b(?:teste unitario|testes unitarios|integracao|end to end|e2e)\b"),
        "Eu separaria testes por objetivo: unitários validam regras isoladas e são rápidos; "
        "integração valida banco, filas e serviços reais; end-to-end percorre o fluxo do usuário. "
        "Eu manteria muitos testes rápidos, integrações nos limites críticos e poucos E2E estáveis, "
        "sem usar mocks para esconder contratos importantes.",
    ),
    (
        re.compile(r"\bpytest\b|\bfixtures?\b"),
        "Eu usaria pytest pela descoberta simples, assertions legíveis, parametrização e "
        "fixtures. Fixtures preparariam dependências com escopo explícito e cleanup garantido; "
        "parametrize cobriria variações sem duplicação. Eu evitaria fixtures globais e complexas "
        "que escondem o estado necessário para entender o teste.",
    ),
    (
        re.compile(r"\bsolid\b"),
        "Eu resumiria SOLID como cinco princípios para reduzir acoplamento e facilitar evolução: "
        "responsabilidade única, aberto-fechado, substituição de Liskov, segregação de interfaces "
        "e inversão de dependência. Eu os aplicaria como guias para problemas observados, não "
        "como motivo para criar abstrações antes de existir variação real.",
    ),
    (
        re.compile(r"\bddd\b|domain driven design|design orientado a dominio"),
        "Eu definiria DDD como uma abordagem que coloca o domínio e a linguagem do negócio no "
        "centro do design. Eu identificaria bounded contexts, entidades, value objects, agregados "
        "e serviços de domínio, mantendo invariantes dentro dos limites corretos. Nem todo CRUD "
        "precisa de DDD completo; a complexidade do negócio deve justificar a estrutura.",
    ),
    (
        re.compile(r"clean architecture|arquitetura limpa|hexagonal"),
        "Eu estruturaria uma arquitetura limpa ou hexagonal mantendo regras de negócio no núcleo "
        "e dependências externas atrás de portas e adaptadores. Interface HTTP, ORM e serviços "
        "externos dependeriam dos casos de uso, não o contrário. Isso melhora testes e troca de "
        "infraestrutura, desde que a separação não crie camadas sem responsabilidade real.",
    ),
    (
        re.compile(r"injecao de dependencia|dependency injection"),
        "Eu definiria injeção de dependência como fornecer a um componente as dependências de "
        "que ele precisa, em vez de criá-las internamente. Isso reduz acoplamento, explicita "
        "contratos e facilita testes. Eu preferiria injeção por construtor ou parâmetro e evitaria "
        "um service locator global que esconda dependências.",
    ),
    (
        re.compile(r"\b(?:kafka|event streaming)\b"),
        "Eu definiria Kafka como uma plataforma distribuída de eventos baseada em logs "
        "particionados. Produtores publicam em tópicos, consumidores leem por grupo e offsets "
        "permitem reprocessamento. Eu projetaria chaves de partição, contratos de eventos, "
        "idempotência, retenção, tratamento de falhas e observabilidade do lag.",
    ),
    (
        re.compile(r"\b(?:rabbitmq|amqp)\b"),
        "Eu definiria RabbitMQ como um broker de mensagens que roteia publicações por exchanges "
        "até filas consumidas por workers. Eu escolheria exchange e routing key conforme o fluxo, "
        "configuraria acknowledgements, durabilidade, prefetch, retry com limite e dead-letter "
        "queue, mantendo consumidores idempotentes.",
    ),
    (
        re.compile(r"\bgraphql\b"),
        "Eu definiria GraphQL como uma linguagem de consulta e runtime com schema tipado, na qual "
        "o cliente escolhe os campos necessários. Ele reduz overfetching, mas exige limites de "
        "profundidade e custo, autorização por campo ou recurso, batching para evitar N+1, cache "
        "planejado e evolução cuidadosa do schema.",
    ),
    (
        re.compile(r"\bwebhooks?\b"),
        "Eu definiria webhook como uma notificação HTTP enviada quando um evento ocorre. Eu "
        "assinaria o payload, validaria timestamp e segredo, responderia rápido e processaria em "
        "fila. Como entregas podem repetir ou chegar fora de ordem, usaria identificador de evento, "
        "idempotência, retries e auditoria.",
    ),
    (
        re.compile(r"rate limit|rate limiting|limitacao de requisicoes"),
        "Eu aplicaria rate limiting para limitar consumo por usuário, token, IP ou operação. "
        "Escolheria uma janela fixa, deslizante ou token bucket conforme o tráfego, armazenaria "
        "contadores de forma consistente e devolveria 429 com orientação de retry. Limite de "
        "requisições complementa, mas não substitui, autenticação e proteção contra abuso.",
    ),
    (
        re.compile(r"observabilidade|logs?.{0,20}metricas?.{0,20}trac"),
        "Eu trataria observabilidade pelos três sinais principais: logs estruturados explicam "
        "eventos, métricas mostram tendências e alertas, e traces conectam uma requisição entre "
        "serviços. Eu adicionaria correlation ID, latência, taxa de erros e saturação, criando "
        "alertas por impacto no usuário e evitando registrar segredos ou dados pessoais.",
    ),
    (
        re.compile(r"balanceador de carga|load balancer|escalabilidade horizontal"),
        "Eu escalaria horizontalmente mantendo instâncias stateless atrás de um balanceador, "
        "externalizando sessão e arquivos quando necessário. Antes disso, mediria CPU, memória, "
        "I/O, banco e filas para atacar o gargalo real. Também definiria health checks, timeout, "
        "autoscaling, cache e estratégia para falhas parciais.",
    ),
    (
        re.compile(r"assincrono.{0,20}sincrono|sincrono.{0,20}assincrono"),
        "Eu diferenciaria assim: no fluxo síncrono, quem chama espera a conclusão; no assíncrono, "
        "o trabalho pode continuar e o resultado chega depois por fila, evento ou callback. Eu "
        "usaria assíncrono para I/O concorrente e tarefas demoradas, cuidando de timeout, retries, "
        "idempotência, ordenação e observabilidade.",
    ),
    (
        re.compile(r"threads?.{0,20}processos?|processos?.{0,20}threads?"),
        "Eu usaria threads para concorrência com memória compartilhada, especialmente em I/O, "
        "e processos para isolamento e paralelismo de CPU. Em Python, o GIL limita threads em "
        "código Python intensivo em CPU, mas não impede ganhos em I/O. A escolha considera custo "
        "de comunicação, segurança do estado e perfil medido da carga.",
    ),
    (
        re.compile(r"\bbig\s*o\b|complexidade algoritmica"),
        "Eu usaria Big O para descrever como tempo ou memória crescem com a entrada. O(1) é "
        "constante, O(log n) cresce lentamente, O(n) é linear e O(n²) costuma ficar caro em "
        "volumes grandes. Eu também consideraria constantes, distribuição real dos dados e "
        "medições, porque a notação não conta toda a história de desempenho.",
    ),
    (
        re.compile(r"\bfastapi\b"),
        "Eu definiria FastAPI como um framework Python para APIs baseado em type hints, Starlette "
        "e Pydantic. Ele oferece validação, serialização e documentação OpenAPI automáticas e "
        "suporta async. Eu separaria rotas, schemas, serviços e persistência, cuidando de ciclo de "
        "vida, dependências, autenticação, testes e operações bloqueantes dentro de rotas async.",
    ),
    (
        re.compile(r"\btypescript\b"),
        "Eu definiria TypeScript como JavaScript com um sistema estático de tipos e recursos de "
        "análise em tempo de desenvolvimento. Interfaces, unions, generics e narrowing tornam "
        "contratos mais explícitos, mas os tipos são removidos no build; por isso dados externos "
        "ainda precisam de validação em tempo de execução.",
    ),
    (
        re.compile(r"\breact(?:js)?\b"),
        "Eu definiria React como uma biblioteca para construir interfaces por componentes e "
        "estado. Eu manteria estado mínimo, fluxo de dados previsível, efeitos apenas para "
        "sincronização externa e componentes acessíveis. Para desempenho, mediria renderizações "
        "antes de aplicar memoização e trataria carregamento, erro e cache de dados explicitamente.",
    ),
    (
        re.compile(r"\bnode(?:\.js|js)?\b"),
        "Eu definiria Node.js como um runtime JavaScript orientado a eventos, com I/O não "
        "bloqueante sobre o event loop. Ele funciona bem para APIs e aplicações intensivas em "
        "I/O; tarefas pesadas de CPU devem ir para worker threads, processos ou outro serviço. "
        "Eu também cuidaria de streams, backpressure, erros assíncronos e encerramento gracioso.",
    ),
)


def broad_technical_answer(normalized_question: str) -> str | None:
    for pattern, answer in _RULES:
        if pattern.search(normalized_question):
            return answer
    return None
