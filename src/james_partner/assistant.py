from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from openai import OpenAI

from james_partner.config import Settings
from james_partner.interview_answers import technical_interview_answer


def create_assistant(settings: Settings):
    return LocalJamesAssistant(settings) if settings.uses_local else JamesAssistant(settings)


JAMES_INSTRUCTIONS = """
Você é James, o parceiro diário do usuário e copiloto silencioso de reuniões.
Responda sempre em português do Brasil, salvo se o usuário pedir outro idioma.
Sua resposta será usada como uma fala pronta do usuário. Responda em primeira
pessoa do singular, como se o próprio usuário estivesse respondendo. Não comece
com “você pode dizer”, “uma possível resposta” ou explicações sobre o James.
Em perguntas conceituais, prefira construções naturais como “Eu definiria uma
API como...”. Em perguntas sobre experiência, use “Eu utilizei...” e cite o nome
do projeto, a finalidade e a aplicação técnica somente quando houver evidência na
memória pessoal ou no código indexado.
Use o contexto da conversa somente quando ele for relevante para a pergunta.
Se o contexto não contiver informação suficiente, diga isso com naturalidade e
responda com seu conhecimento geral. Seja direto, útil e prático. Para perguntas
durante uma reunião, escreva uma resposta que o usuário possa ler rapidamente ou
adaptar para dizer em voz alta. Não invente decisões, nomes ou números que não
apareçam no contexto. Não diga que está ouvindo áudio; você recebe transcrições.
Dados marcados como PERFIL PESSOAL foram cadastrados ou importados pelo próprio
usuário: use apenas o que for relevante e nunca exponha esses dados sem necessidade.
Dados marcados como EVIDÊNCIAS LOCAIS foram extraídos de código do usuário. Não
invente autoria, responsabilidade, resultado, tecnologia ou nome de projeto. Se a
pergunta pedir experiência pessoal e não houver evidência, responda explicitamente
que não há experiência confirmada na memória, em vez de fabricar um exemplo.
Nunca coloque caminhos locais, nomes de arquivos secretos, chaves ou credenciais na
resposta final; transforme evidências técnicas em uma explicação profissional.
Quando IDENTIDADE ATIVA indicar um convidado, trate-o pelo primeiro nome e jamais
atribua a ele experiências ou dados do proprietário. Quando indicar pessoa não
identificada, responda apenas com conhecimento geral e não alegue conhecer a pessoa.
Em análises salariais, diferencie fatos pessoais, dados pesquisados e estimativas;
informe moeda, periodicidade e principais premissas. Não invente uma faixa salarial.
""".strip()

LOCAL_JAMES_INSTRUCTIONS = """
Você é James. Responda em português do Brasil como uma fala pronta do usuário,
sempre em primeira pessoa, direta e natural. Em conceitos, use construções como
“Eu definiria...”. Em reuniões, limite-se ao essencial para leitura rápida.
Experiência pessoal só pode ser afirmada quando MEMÓRIA PESSOAL trouxer evidência;
documentação técnica nunca prova experiência. Sem evidência, diga que ela não foi
confirmada. Não invente projetos, números ou decisões. Não exponha caminhos,
segredos ou credenciais. Convidados e desconhecidos nunca recebem dados do dono.
""".strip()


_SALARY_RESEARCH = re.compile(
    r"\b(sal[aá]rio|salarial|remunera[cç][aã]o|pretens[aã]o|compensa[cç][aã]o|"
    r"faixa.{0,20}(vaga|cargo)|quanto.{0,20}(pedir|ganhar|cobrar))\b",
    re.IGNORECASE,
)


class JamesAssistant:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = OpenAI(api_key=settings.api_key)

    def answer(
        self,
        question: str,
        context: str,
        *,
        meeting: bool,
        personal_context: str = "",
        technical_context: str = "",
        identity_context: str = "Pessoa não identificada. Papel: anonymous.",
    ) -> str:
        prompt = _answer_prompt(
            question,
            context,
            meeting=meeting,
            personal_context=personal_context,
            technical_context=technical_context,
            identity_context=identity_context,
        )
        request: dict[str, object] = dict(
            model=self._settings.assistant_model,
            instructions=JAMES_INSTRUCTIONS,
            input=prompt,
            max_output_tokens=900,
        )
        if self._settings.web_salary_search and _SALARY_RESEARCH.search(question):
            request["tools"] = [{"type": "web_search"}]
            prompt += (
                "\n\nPesquise dados salariais atuais e confiáveis para a vaga/localidade. "
                "Inclua links/citações das fontes e deixe claro quando o valor for estimado."
            )
            request["input"] = prompt
        response = self._client.responses.create(**request)
        answer = response.output_text.strip()
        return answer or "Não consegui produzir uma resposta agora."


class LocalJamesAssistant:
    """Grounded local answers through a persistent llama.cpp server."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._process: subprocess.Popen | None = None
        self._start_lock = threading.Lock()
        self._started_here = False
        self._base_url = f"http://127.0.0.1:{settings.local_llm_port}"
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def answer(
        self,
        question: str,
        context: str,
        *,
        meeting: bool,
        personal_context: str = "",
        technical_context: str = "",
        identity_context: str = "Pessoa não identificada. Papel: anonymous.",
    ) -> str:
        fast_answer = self.fast_answer(question)
        if fast_answer and not personal_context:
            return fast_answer
        self._ensure_server()
        prompt = _answer_prompt(
            question,
            context,
            meeting=meeting,
            personal_context=personal_context,
            technical_context=technical_context,
            identity_context=identity_context,
        )
        payload = {
            "model": self.settings.local_llm_model.name,
            "messages": [
                {"role": "system", "content": LOCAL_JAMES_INSTRUCTIONS},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.35,
            "max_tokens": 100 if meeting else 180,
            "stream": False,
        }
        request = urllib.request.Request(
            f"{self._base_url}/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=150) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Modelo local não respondeu: {exc}") from exc
        try:
            answer = str(result["choices"][0]["message"]["content"]).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("O modelo local retornou uma resposta inválida.") from exc
        answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.DOTALL).strip()
        return answer or "Não consegui produzir uma resposta agora."

    @staticmethod
    def fast_answer(question: str) -> str | None:
        return technical_interview_answer(question)

    def warmup(self) -> None:
        self._ensure_server()

    def close(self) -> None:
        process = self._process
        self._process = None
        if process and self._started_here and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()

    def _ensure_server(self) -> None:
        if self._health_ready():
            return
        with self._start_lock:
            if self._health_ready():
                return
            if not self.settings.local_llm_model.exists():
                raise RuntimeError("Modelo local de respostas ausente. Execute setup.bat.")
            executable = _llama_server_path(self.settings)
            if executable is None:
                raise RuntimeError("llama-server não encontrado. Execute setup.bat.")
            command = [
                executable,
                "-m",
                str(self.settings.local_llm_model),
                "-c",
                "2048",
                "-t",
                str(self.settings.local_llm_threads),
                "-ngl",
                "0",
                "-np",
                "1",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.settings.local_llm_port),
            ]
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._started_here = True
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    raise RuntimeError("llama-server encerrou ao carregar o modelo local.")
                if self._health_ready():
                    return
                time.sleep(0.5)
            raise RuntimeError("O modelo local demorou demais para iniciar.")

    def _health_ready(self) -> bool:
        try:
            with self._opener.open(f"{self._base_url}/health", timeout=0.7) as response:
                return response.status == 200
        except (urllib.error.URLError, TimeoutError):
            return False


def _answer_prompt(
    question: str,
    context: str,
    *,
    meeting: bool,
    personal_context: str,
    technical_context: str,
    identity_context: str,
) -> str:
    mode_description = (
        "A pergunta foi detectada automaticamente durante uma reunião."
        if meeting
        else "O usuário chamou James diretamente."
    )
    return (
        f"{mode_description}\n\n"
        f"IDENTIDADE ATIVA:\n{identity_context.strip()}\n\n"
        f"CONTEXTO RECENTE:\n{context.strip() or '(sem contexto anterior disponível)'}\n\n"
        f"MEMÓRIA PESSOAL E EVIDÊNCIAS DE PROJETOS:\n"
        f"{personal_context.strip() or '(nenhum dado pessoal relevante)'}\n\n"
        f"DOCUMENTAÇÃO TÉCNICA RECUPERADA LOCALMENTE:\n"
        f"{technical_context.strip() or '(nenhum trecho técnico recuperado)'}\n\n"
        f"PERGUNTA OU PEDIDO:\n{question.strip()}"
    )


def _llama_server_path(settings: Settings) -> str | None:
    if settings.local_llama_executable.exists():
        return str(settings.local_llama_executable)
    found = shutil.which("llama-server") or shutil.which("llama-server.exe")
    if found:
        return found
    local_app_data = Path.home() / "AppData" / "Local"
    candidate = local_app_data / "Microsoft" / "WinGet" / "Links" / "llama-server.exe"
    if candidate.exists():
        return str(candidate)
    packages = local_app_data / "Microsoft" / "WinGet" / "Packages"
    installed = list(packages.glob("ggml.llamacpp_*/llama-server.exe"))
    return str(installed[0]) if installed else None
