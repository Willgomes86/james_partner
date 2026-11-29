# James — parceiro diário

James é um assistente desktop para Windows, com funcionamento local e gratuito
por padrão. Ele ouve o microfone e, no modo reunião, também o áudio reproduzido
pelo computador. Conforme perguntas surgem na conversa, coloca na tela uma
resposta curta em primeira pessoa, pronta para o Willyan adaptar ou ler.

## O que já funciona

- modo normal ativado pela palavra `James`;
- modo reunião contínuo, sem precisar chamar James em cada pergunta;
- captura do microfone e do áudio do Meet/Teams pelo loopback WASAPI;
- transcrição local em português com whisper.cpp;
- detecção de perguntas e pedidos como “defina”, “explique” e “fale sobre”;
- respostas rápidas para API/REST, Python, Django, Django REST Framework, Celery,
  Redis, PostgreSQL, HTML, CSS, JavaScript, AWS/GCP, OpenCV e fundamentos;
- respostas de entrevista sobre arquitetura web, code review/GitHub, backlog,
  acompanhamento de entregas e orientação de profissionais juniores;
- pesquisa local em quase 45 mil trechos de 12 fontes técnicas oficiais;
- modelo Qwen local para perguntas fora da biblioteca rápida;
- respostas redigidas como se o usuário estivesse falando: “Eu definiria...”,
  “Eu separaria...” e, quando houver evidência, “Eu utilizei...”;
- memória pessoal criptografada, currículo, LinkedIn exportado e descrição da vaga;
- indexação direta do código-fonte dos projetos, mesmo sem README;
- reconhecimento facial local do proprietário e de convidados;
- bloqueio e auditoria de tentativas de convidados acessarem dados do proprietário;
- histórico visual cumulativo de perguntas e respostas durante toda a sessão;
- nenhuma gravação permanente das reuniões.

O modo visual é o modo disponível no provedor local atual. A voz privada por
headset continua disponível somente ao usar o provedor OpenAI opcional.

## Pasta correta

```text
E:\Willyan\Python\Python_Scripts\James_partiner
```

## Instalação

No Prompt de Comando, abra a pasta acima e execute:

```bat
setup.bat
start_james.bat
```

No PowerShell:

```powershell
.\setup.ps1
.\start_james.ps1
```

Se a política do PowerShell impedir o script:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\start_james.ps1
```

O primeiro `setup` baixa os modelos verificados, o runtime de CPU e 12 conjuntos
de documentação. Depois disso, transcrição, busca e respostas locais funcionam
sem chave de API. A internet só é necessária novamente para atualizar ou baixar
esses recursos.

Os principais arquivos locais são:

- whisper.cpp e dois modelos de transcrição, aproximadamente 105 MB;
- Qwen2.5 0,5B quantizado, aproximadamente 491 MB;
- runtime llama.cpp para CPU, aproximadamente 18 MB compactado;
- documentação de Python, Django, DRF, Celery, Redis, HTML/CSS/JavaScript/MDN,
  OpenAPI, PostgreSQL, OpenCV, GitHub e snapshots oficiais de AWS/GCP.

## Uso em reunião

1. Abra James e clique em **Iniciar James**.
2. Clique em **Iniciar modo reunião** ou diga “James, modo reunião”.
3. Continue a conversa normalmente.
4. Perguntas como as seguintes aparecem com resposta sem a palavra James:

   - “Defina uma API REST.”
   - “Explique como o Celery trabalha com Redis.”
   - “Qual a diferença entre serializer e model?”
   - “Fale sobre Django REST Framework.”
   - “Como modelar e otimizar um banco PostgreSQL?”
   - “Como você organiza um backlog técnico?”
   - “Como você faria uma revisão de código no GitHub?”

5. Clique em **Encerrar modo reunião** ou diga “James, encerrar reunião”.

O whisper.cpp fecha uma fala após cerca de 650 ms de silêncio. Perguntas curtas usam
o modelo rápido; falas longas de reunião usam o modelo base para preservar contexto.
O áudio recebe normalização de volume e um vocabulário técnico em português. As
respostas da biblioteca rápida aparecem imediatamente depois da transcrição.
Perguntas livres que dependem do Qwen podem levar dezenas de segundos no AMD A10.

O James usa uma heurística conservadora: frases afirmativas comuns entram no
contexto, mas somente perguntas ou pedidos de explicação disparam uma resposta.
Isso reduz respostas indesejadas durante a reunião. Para desligar a detecção
automática, defina `JAMES_PROACTIVE_ANSWERS=false` no `.env`.

Avise os participantes e obtenha o consentimento necessário antes de transcrever
uma reunião.

## Conhecimento técnico local

O James não foi “treinado” novamente com as documentações. Ele usa RAG local:

1. a fala é transcrita;
2. os termos técnicos são procurados no índice SQLite FTS5;
3. os trechos oficiais mais relevantes são enviados ao modelo local;
4. o modelo redige a resposta em primeira pessoa.

Para as perguntas mais frequentes da vaga, existe ainda uma biblioteca rápida de
respostas independentes de versão, baseada nas mesmas fontes oficiais. Ela evita a
espera do modelo em processadores antigos. Documentação técnica nunca é tratada
como prova de experiência pessoal.

As fontes baixadas incluem Python, Django, Django REST Framework, FastAPI,
Celery, Redis, HTML/CSS/JavaScript/MDN, TypeScript, React, Node.js, OpenAPI,
PostgreSQL, OpenCV, Git, GitHub Docs, Docker, Kubernetes, pytest, OWASP Cheat
Sheet Series e snapshots oficiais selecionados de AWS e GCP.

Para atualizar os snapshots e reconstruir o índice:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
.\.venv\Scripts\python.exe -m james_partner.knowledge_sources .\.james_data --update
```

## Memória pessoal e projetos

Abra **Memória pessoal** para cadastrar perfil, currículo, exportação oficial do
LinkedIn, descrição da vaga, pretensão salarial e projetos. O cofre fica em:

```text
.james_data\personal.vault
```

O conteúdo é criptografado e a chave fica separada no Gerenciador de Credenciais
do Windows. Para projetos, James analisa arquivos de implementação Python,
JavaScript, TypeScript, Java, C#, Go, Rust, PHP, Ruby, Kotlin, SQL e outros. Ele
extrai imports, classes, funções, rotas, tarefas e tecnologias; README é apenas
uma fonte adicional.

Uma resposta pessoal só pode afirmar experiência quando o código ou a memória
traz evidência. Por exemplo:

> Onde eu utilizei Celery?

Com evidência, James pode responder:

> Eu utilizei Celery no projeto XYZ para processar tarefas assíncronas...

Sem evidência, ele informa que não encontrou experiência confirmada, em vez de
inventar um projeto.

## Identidade e privacidade

Em **Memória pessoal > Pessoas**, cadastre primeiro o proprietário olhando para a
webcam. Depois, o proprietário pode cadastrar convidados. A webcam é usada por
alguns segundos para identificar quem está diante do computador; as imagens ficam
somente na memória, e apenas os vetores faciais são guardados no cofre criptografado.

- proprietário: pode consultar perfil, projetos, currículo e auditoria;
- convidado: recebe conhecimento técnico geral, mas não dados do proprietário;
- público: usado quando nenhum rosto é reconhecido.

Se um convidado perguntar “O que o Willyan mais usa no computador?”, James bloqueia
o pedido e registra a tentativa. Quando o proprietário retorna e é reconhecido,
recebe o alerta da sessão.

Esse controle identifica o rosto diante da webcam; ele não reconhece cada voz de
uma reunião remota. Uma webcam comum também não oferece antisspoofing equivalente
ao Windows Hello, então isso é uma proteção de conveniência, não substituto do
bloqueio do Windows.

No modo local:

- o áudio não é enviado para OpenAI ou outro serviço;
- cada trecho usa um WAV temporário, excluído logo após a transcrição;
- a transcrição da reunião permanece somente na memória da execução;
- o índice técnico é público; dados pessoais continuam no cofre criptografado;
- o comentário visual sobre aparência ou emoções permanece desativado.

Perguntas e respostas ficam no painel em ordem cronológica durante toda a execução.
Use **Limpar histórico** quando quiser remover o conteúdo visual. Esse histórico não
é gravado em disco e também é apagado ao entrar no modo de resposta privada.

## Configuração opcional

Copie `.env.example` para `.env` apenas quando quiser alterar os padrões. Opções
principais:

- `JAMES_PROVIDER=local` mantém o modo gratuito;
- `JAMES_MICROPHONE` escolhe o microfone; vazio prioriza o fone e evita webcams;
- `JAMES_SPEAKER` escolhe a saída usada para captura de loopback;
- `JAMES_LOCAL_VAD_DB` ajusta a sensibilidade da fala;
- `JAMES_LOCAL_SILENCE_MS` ajusta o fechamento de cada frase;
- `JAMES_LOCAL_WHISPER_THREADS` ajusta a CPU usada na transcrição;
- `JAMES_LOCAL_LLM_THREADS` ajusta o uso da CPU;
- `JAMES_FACE_RECOGNITION` ativa ou desativa identificação facial;
- `JAMES_EXCLUDE_FROM_CAPTURE` pede ao Windows para ocultar a janela de capturas.

Para voltar à API paga opcional, use `JAMES_PROVIDER=openai` e uma chave válida.
O plano ChatGPT Plus não inclui créditos de API.

## Desenvolvimento e testes

```powershell
.\test.ps1
```

Módulos principais:

```text
src/james_partner/
  app.py                 interface desktop
  assistant.py           respostas OpenAI e Qwen local
  audio.py               microfone e loopback WASAPI
  commands.py            comandos e detecção de perguntas
  controller.py          estados e coordenação
  face_recognition.py    identificação facial local
  identity.py            claims temporárias e regras de acesso
  interview_answers.py   respostas técnicas locais rápidas
  knowledge.py           índice e recuperação das documentações
  knowledge_sources.py   atualização das fontes oficiais
  local_resources.py     downloads verificados dos runtimes/modelos
  local_transcription.py VAD e whisper.cpp local
  personal_memory.py     cofre e indexação de código
  reading.py             permanência da resposta durante a fala
```

## Limites atuais

- perguntas livres fora da biblioteca rápida podem ser lentas no AMD A10;
- o modelo local pequeno é menos capaz que modelos pagos e pode exigir revisão;
- não há diarização nem reconhecimento dos participantes remotos pela voz;
- o loopback depende de o dispositivo correto de saída do Windows estar selecionado;
- não há cancelamento de eco avançado;
- PDFs digitalizados precisam de OCR antes da importação;
- o índice dos projetos deve ser atualizado quando o código mudar;
- pesquisa salarial atual na web e voz privada não fazem parte do modo local.
