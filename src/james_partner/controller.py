from __future__ import annotations

import queue
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from james_partner.assistant import create_assistant
from james_partner.audio import AudioCaptureManager
from james_partner.commands import CommandAction, CommandParser, looks_like_question, normalize
from james_partner.config import Settings
from james_partner.context import RollingContext
from james_partner.events import AnswerMode, EventKind, JamesEvent, JamesMode
from james_partner.face_recognition import FaceMatch, FaceRecognitionService
from james_partner.identity import AccessPolicy, IdentityClaims
from james_partner.knowledge import KnowledgeBase
from james_partner.personal_memory import PersonalVault
from james_partner.reading import ReadingTracker
from james_partner.speech import PrivateSpeech
from james_partner.transcription import create_transcriber


class JamesController:
    def __init__(
        self,
        settings: Settings,
        *,
        assistant=None,
        audio=None,
        transcriber=None,
        vault=None,
        knowledge=None,
        speech=None,
        face_service=None,
    ) -> None:
        self.settings = settings
        self.events: queue.Queue[JamesEvent] = queue.Queue(maxsize=1_000)
        self.mode = JamesMode.STOPPED
        self._parser = CommandParser(settings.wake_word)
        self._context = RollingContext(minutes=settings.context_minutes)
        self._knowledge = knowledge or KnowledgeBase(settings.data_dir)
        self._assistant = assistant or create_assistant(settings)
        self._vault = vault or PersonalVault(settings.data_dir)
        self._audio = audio or AudioCaptureManager(
            sample_rate=settings.sample_rate,
            chunk_frames=settings.chunk_frames,
            microphone_name=settings.microphone_name,
            speaker_name=settings.speaker_name,
            on_pcm=self._on_pcm,
            on_level=self._on_level,
            on_error=self._on_error,
            on_voice_presence=self._on_voice_presence,
            voice_presence_db=settings.voice_presence_db,
        )
        self._transcriber = transcriber or create_transcriber(
            settings,
            on_partial=self._on_partial,
            on_transcript=self.handle_transcript,
            on_status=self._on_status,
            on_error=self._on_error,
        )
        self._speech = speech or PrivateSpeech(settings)
        self._face = face_service
        if self._face is None and settings.face_recognition:
            self._face = FaceRecognitionService(
                self._vault,
                settings.data_dir,
                camera_index=settings.camera_index,
                on_result=self._on_face_result,
                on_status=self._on_status,
                on_error=self._on_error,
            )
        self._identity = IdentityClaims.unknown(
            lifetime_seconds=settings.face_session_seconds
        )
        self._face_check_complete = threading.Event()
        self._face_check_complete.set()
        self._blocked_since_owner = 0
        self.answer_mode = (
            AnswerMode.PRIVATE_AUDIO
            if settings.response_mode in {"audio", "private", "private_audio"}
            else AnswerMode.VISUAL
        )
        self._reading = ReadingTracker(
            silence_seconds=settings.hide_after_silence_seconds
        )
        self._reading_lock = threading.RLock()
        self._armed_until = 0.0
        self._executor = ThreadPoolExecutor(
            max_workers=1 if settings.uses_local else 2,
            thread_name_prefix="james-answer",
        )
        self._answer_lock = threading.Lock()
        self._recent_questions: dict[str, float] = {}
        self._last_meeting_face_check = 0.0

    @property
    def vault(self) -> PersonalVault:
        return self._vault

    @property
    def face_service(self):
        return self._face

    @property
    def identity_claims(self) -> IdentityClaims:
        return self._identity

    def start(self) -> None:
        if self.mode != JamesMode.STOPPED:
            return
        if not self.settings.configured:
            raise RuntimeError("Configure o provedor do James antes de iniciar.")

        self._set_mode(JamesMode.STANDBY)
        self._emit(
            EventKind.OUTPUT_MODE,
            self.answer_mode.value,
            {"mode": self.answer_mode.value},
        )
        self._emit_identity()
        try:
            self._transcriber.start()
            defaults = self._audio.start()
        except Exception:
            self._transcriber.stop()
            self._set_mode(JamesMode.STOPPED)
            raise
        self._emit(
            EventKind.DEVICES,
            payload={
                "microphone": defaults.microphone,
                "speaker": defaults.speaker,
            },
        )
        self._on_status("Inicializando áudio e transcrição...")
        if self.settings.uses_local:
            self._on_status(
                f"James está ouvindo por {defaults.microphone}. "
                "Diga “James” ou inicie o modo reunião."
            )

    def stop(self) -> None:
        if self.mode == JamesMode.STOPPED:
            return
        self._speech.stop()
        self._audio.stop()
        self._transcriber.stop()
        self._context.clear()
        self._set_mode(JamesMode.STOPPED)
        self._on_status("James está parado.")

    def set_answer_mode(self, mode: AnswerMode) -> None:
        self.answer_mode = mode
        self._speech.stop()
        with self._reading_lock:
            self._reading.clear()
        self._emit(EventKind.ANSWER_CLEAR)
        self._emit(EventKind.OUTPUT_MODE, mode.value, {"mode": mode.value})
        if mode == AnswerMode.PRIVATE_AUDIO:
            self._on_status(
                "Modo privado ativo: respostas somente na saída de áudio selecionada."
            )
        else:
            self._on_status("Modo visual ativo: respostas serão exibidas na tela.")

    def set_private_output(self, name: str | None) -> None:
        self._speech.set_output(name)

    def tick(self, *, now: float | None = None) -> None:
        if self._identity.role != "anonymous" and self._identity.expired(now=now):
            self._identity = IdentityClaims.unknown(
                lifetime_seconds=self.settings.face_session_seconds
            )
            self._emit_identity()
        instant = time.monotonic() if now is None else now
        if (
            self.mode == JamesMode.MEETING
            and self._face
            and self._vault.identities
            and instant - self._last_meeting_face_check >= 45
        ):
            self._last_meeting_face_check = instant
            self._on_voice_presence()
        with self._reading_lock:
            if not self._reading.should_hide(now=now):
                return
            self._reading.clear()

    def close(self) -> None:
        self.stop()
        if self._face:
            self._face.close()
        close_assistant = getattr(self._assistant, "close", None)
        if close_assistant:
            close_assistant()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def enter_meeting(self) -> None:
        if self.mode == JamesMode.STOPPED:
            return
        self._context.clear()
        set_transcription_mode = getattr(self._transcriber, "set_meeting_mode", None)
        if set_transcription_mode:
            set_transcription_mode(True)
        self._audio.set_meeting_mode(True)
        self._set_mode(JamesMode.MEETING)
        self._last_meeting_face_check = 0.0
        self._on_voice_presence()
        self._on_status(
            "Modo reunião ativo: perguntas serão detectadas e respondidas automaticamente."
        )

    def exit_meeting(self) -> None:
        if self.mode == JamesMode.STOPPED:
            return
        self._audio.set_meeting_mode(False)
        set_transcription_mode = getattr(self._transcriber, "set_meeting_mode", None)
        if set_transcription_mode:
            set_transcription_mode(False)
        self._set_mode(JamesMode.STANDBY)
        self._on_status("Modo reunião encerrado. James voltou ao modo de espera.")

    def handle_transcript(self, transcript: str) -> None:
        text = transcript.strip()
        if not text or self.mode == JamesMode.STOPPED:
            return

        if self.answer_mode == AnswerMode.VISUAL:
            with self._reading_lock:
                progress = self._reading.observe_speech(text)
            if progress:
                self._emit(
                    EventKind.READING_PROGRESS,
                    payload={"progress": progress},
                )

        armed = self.mode == JamesMode.ARMED and time.monotonic() <= self._armed_until
        if self.mode == JamesMode.ARMED and not armed:
            self._set_mode(JamesMode.STANDBY)

        command = self._parser.parse(text, armed=armed)
        visible = self.mode == JamesMode.MEETING or command.action != CommandAction.NONE
        if visible:
            self._emit(EventKind.TRANSCRIPT, text)

        if command.action == CommandAction.ARM:
            self._armed_until = (
                time.monotonic() + self.settings.activation_timeout_seconds
            )
            self._set_mode(JamesMode.ARMED)
            self._on_status("James ativado. Pode falar.")
            return

        if command.action == CommandAction.ENTER_MEETING:
            self.enter_meeting()
            return

        if command.action == CommandAction.EXIT_MEETING:
            self.exit_meeting()
            return

        if command.action == CommandAction.SET_AUDIO:
            self.set_answer_mode(AnswerMode.PRIVATE_AUDIO)
            return

        if command.action == CommandAction.SET_VISUAL:
            self.set_answer_mode(AnswerMode.VISUAL)
            return

        if command.action == CommandAction.ASK:
            meeting = self.mode == JamesMode.MEETING
            if meeting:
                self._context.add(command.query)
            else:
                self._set_mode(JamesMode.STANDBY)
            if self._face_check_complete.is_set() and self._deny_if_private(command.query):
                return
            self._submit_answer(command.query, meeting=meeting, proactive=False)
            return

        if self.mode == JamesMode.MEETING:
            self._context.add(text)
            if self.settings.proactive_answers and looks_like_question(text):
                if not self._face_check_complete.is_set() or not self._deny_if_private(text):
                    self._submit_answer(text, meeting=True, proactive=True)

    def _submit_answer(self, question: str, *, meeting: bool, proactive: bool) -> None:
        cleaned = question.strip()
        if not cleaned or self._is_duplicate_question(cleaned):
            return
        context = self._context.render() if meeting else ""
        if self.settings.uses_local:
            context = context[-1_400:]
        self._emit(
            EventKind.ANSWER_STARTED,
            "James está pensando...",
            {
                "question": cleaned,
                "proactive": proactive,
                "answer_mode": self.answer_mode.value,
            },
        )
        if self._face_check_complete.is_set():
            identity_answer = self._identity_question_answer(cleaned)
            if identity_answer:
                self._deliver_answer(
                    identity_answer, question=cleaned, proactive=proactive
                )
                return
        fast_answer = getattr(self._assistant, "fast_answer", None)
        if fast_answer:
            try:
                answer = fast_answer(cleaned)
            except Exception as exc:
                self._on_error(f"Resposta técnica rápida: {exc}")
            else:
                if answer:
                    self._deliver_answer(
                        answer, question=cleaned, proactive=proactive
                    )
                    return
        self._executor.submit(
            self._answer_worker, cleaned, context, meeting, proactive
        )

    def _answer_worker(
        self, question: str, context: str, meeting: bool, proactive: bool
    ) -> None:
        try:
            if not self._face_check_complete.wait(timeout=4.0):
                self._identity = IdentityClaims.unknown(
                    lifetime_seconds=self.settings.face_session_seconds
                )
                self._emit_identity()
            identity_answer = self._identity_question_answer(question)
            if identity_answer:
                self._deliver_answer(
                    identity_answer, question=question, proactive=proactive
                )
                return
            if self._deny_if_private(question):
                return
            fast_answer = getattr(self._assistant, "fast_answer", None)
            if fast_answer:
                answer = fast_answer(question)
                if answer:
                    self._deliver_answer(
                        answer, question=question, proactive=proactive
                    )
                    return
            personal_context = ""
            if self._identity.allows("owner_private:read"):
                if not self.settings.uses_local or _PERSONAL_QUESTION.search(question):
                    personal_context = self._vault.relevant_context(
                        question,
                        **({"max_characters": 1_800} if self.settings.uses_local else {}),
                    )
            grounded_experience = _grounded_stack_experience_answer(
                question, personal_context
            )
            if grounded_experience:
                self._deliver_answer(
                    grounded_experience, question=question, proactive=proactive
                )
                return
            professional_summary = _grounded_professional_experience_answer(
                question, personal_context
            )
            if professional_summary:
                self._deliver_answer(
                    professional_summary, question=question, proactive=proactive
                )
                return
            technical_context = self._knowledge.relevant_context(
                question, max_characters=1_200 if self.settings.uses_local else 8_000
            )
            answer = self._assistant.answer(
                question,
                context,
                meeting=meeting,
                personal_context=personal_context,
                technical_context=technical_context,
                identity_context=(
                    f"Pessoa identificada: {self._identity.name}. "
                    f"Papel: {self._identity.role}."
                ),
            )
            self._deliver_answer(answer, question=question, proactive=proactive)
        except Exception as exc:
            self._on_error(f"Não consegui responder: {exc}")

    def _identity_question_answer(self, question: str) -> str | None:
        if not _IDENTITY_QUESTION.search(normalize(question)):
            return None
        if self._identity.role == "owner":
            name = self._vault.profile.full_name or self._identity.name
            title = getattr(self._vault.profile, "professional_title", "").strip()
            return f"Eu sou {name}{f', {title}' if title else ''}."
        if self._identity.role == "guest":
            return f"Você é {self._identity.name}, identificada como pessoa convidada."
        return (
            "Ainda não consegui confirmar quem está falando. Olhe para a webcam "
            "para eu tentar reconhecer seu rosto; sem essa confirmação, não vou "
            "usar os dados pessoais do Willyan."
        )

    def _speak_private(self, answer: str) -> None:
        toggle_streaming = getattr(self._audio, "set_streaming_enabled", None)
        if toggle_streaming:
            toggle_streaming(False)
        self._emit(EventKind.SPEECH_STARTED)
        try:
            self._speech.speak(answer)
        finally:
            if toggle_streaming:
                toggle_streaming(True)
            self._emit(EventKind.SPEECH_FINISHED)

    def _deliver_answer(self, answer: str, *, question: str, proactive: bool) -> None:
        if self.answer_mode == AnswerMode.PRIVATE_AUDIO:
            self._speak_private(answer)
            return
        with self._reading_lock:
            self._reading.show(answer)
        self._emit(
            EventKind.ANSWER,
            answer,
            {"question": question, "proactive": proactive},
        )

    def _deny_if_private(self, question: str) -> bool:
        owner = self._vault.owner_identity
        owner_name = owner.name if owner else (self._vault.profile.full_name or "Willyan")
        if not AccessPolicy.requests_owner_private_data(
            question, self._identity, owner_name=owner_name
        ):
            return False
        answer = AccessPolicy.denial_message(self._identity, owner_name=owner_name)
        self._vault.log_security_event(
            actor_id=self._identity.subject,
            actor_name=self._identity.name,
            action="owner_private_access",
            outcome="blocked",
            detail=question,
        )
        self._blocked_since_owner += 1
        self._emit(
            EventKind.SECURITY_ALERT,
            "Tentativa de acesso a dados privados bloqueada.",
            {"count": self._blocked_since_owner},
        )
        self._deliver_answer(answer, question=question, proactive=False)
        return True

    def _on_voice_presence(self) -> None:
        if self._face and self._vault.identities:
            self._face.request_identification(
                on_started=self._face_check_complete.clear
            )

    def _on_face_result(self, match: FaceMatch | None) -> None:
        if match is None:
            self._identity = IdentityClaims.unknown(
                lifetime_seconds=self.settings.face_session_seconds
            )
            self._emit_identity()
            self._on_status("Rosto não reconhecido. Sessão pública mantida.")
            self._face_check_complete.set()
            return
        previous_role = self._identity.role
        self._identity = IdentityClaims.verified(
            subject=match.person_id,
            name=match.name,
            role=match.role,
            lifetime_seconds=self.settings.face_session_seconds,
        )
        self._emit_identity(confidence=match.confidence)
        self._on_status(f"Olá, {match.name}. Perfil local reconhecido.")
        if match.role == "owner" and previous_role != "owner" and self._blocked_since_owner:
            count = self._blocked_since_owner
            self._blocked_since_owner = 0
            self._emit(
                EventKind.SECURITY_ALERT,
                f"Houve {count} tentativa(s) bloqueada(s) durante sua ausência.",
                {"count": count, "owner_returned": True},
            )
        self._face_check_complete.set()

    def _emit_identity(self, *, confidence: float = 0.0) -> None:
        self._emit(
            EventKind.IDENTITY,
            self._identity.name,
            {
                "subject": self._identity.subject,
                "name": self._identity.name,
                "role": self._identity.role,
                "face_verified": self._identity.face_verified,
                "confidence": confidence,
                "can_manage_memory": self._identity.allows("memory:manage")
                or self._vault.owner_identity is None,
            },
        )

    def _is_duplicate_question(self, question: str) -> bool:
        key = " ".join(question.casefold().split())
        now = time.monotonic()
        with self._answer_lock:
            self._recent_questions = {
                existing: created
                for existing, created in self._recent_questions.items()
                if now - created < 30.0
            }
            if key in self._recent_questions:
                return True
            self._recent_questions[key] = now
            return False

    def _on_pcm(self, pcm16: bytes) -> None:
        self._transcriber.send_audio(pcm16)

    def _on_partial(self, text: str) -> None:
        if self.answer_mode == AnswerMode.VISUAL and text.strip():
            with self._reading_lock:
                progress = self._reading.observe_speech(text)
            if progress:
                self._emit(
                    EventKind.READING_PROGRESS,
                    payload={"progress": progress},
                )
        self._emit(EventKind.PARTIAL_TRANSCRIPT, text)

    def _on_level(self, level_db: float) -> None:
        self._emit(EventKind.LEVEL, payload={"db": level_db})

    def _on_status(self, text: str) -> None:
        self._emit(EventKind.STATUS, text)

    def _on_error(self, text: str) -> None:
        self._emit(EventKind.ERROR, text)

    def _set_mode(self, mode: JamesMode) -> None:
        self.mode = mode
        self._emit(EventKind.MODE, mode.value, {"mode": mode.value})

    def _emit(
        self,
        kind: EventKind,
        text: str = "",
        payload: dict[str, object] | None = None,
    ) -> None:
        event = JamesEvent(kind, text, payload or {}, datetime.now())
        try:
            self.events.put_nowait(event)
        except queue.Full:
            try:
                self.events.get_nowait()
            except queue.Empty:
                pass
            self.events.put_nowait(event)


_PERSONAL_QUESTION = re.compile(
    r"\b(eu|minha?|meus?|experi[eê]ncia|curr[ií]culo|linkedin|sal[aá]rio|vaga|"
    r"projetos?|utilizei|utilizo|utiliza|utilizou|utilizar|usei|usou|implementei|"
    r"trabalhei|atuei|onde|em qual|quem sou|carreira)\b",
    re.IGNORECASE,
)

_IDENTITY_QUESTION = re.compile(
    r"\b(quem sou eu|qual e o meu nome|voce sabe quem eu sou)\b",
    re.IGNORECASE,
)

_EXPERIENCE_QUESTION = re.compile(
    r"(?:\b(?:onde|em qual|qual)\b.*\b(?:projeto|utiliz\w*|us\w*|"
    r"implement\w*|trabalh\w*|aplic\w*)\b|\b(?:minha|sua)\s+experiencia\b|"
    r"\bvoce\s+ja\s+(?:utiliz\w*|trabalh\w*|implement\w*))",
    re.IGNORECASE,
)

_PROFESSIONAL_EXPERIENCE_QUESTION = re.compile(
    r"\b(?:experiencia|trajetoria)\s+(?:profissional|de trabalho)\b",
    re.IGNORECASE,
)


def _grounded_stack_experience_answer(
    question: str, personal_context: str
) -> str | None:
    normalized = normalize(question)
    if not _EXPERIENCE_QUESTION.search(normalized):
        return None

    if "celery" in normalized:
        technology = "Celery"
        evidence_pattern = re.compile(
            r"(?:from\s+celery|import\s+celery|@shared_task|CELERY_[A-Z_]+)",
            re.IGNORECASE,
        )
    elif "redis" in normalized:
        technology = "Redis"
        evidence_pattern = re.compile(
            r"(?:redis://|REDIS_URL|from\s+redis|import\s+redis|django_redis)",
            re.IGNORECASE,
        )
    elif re.search(r"\b(?:assincron\w*|async)\b", normalized):
        technology = "processamento assíncrono"
        evidence_pattern = re.compile(
            r"(?:async\s+def|\bawait\b|\basyncio\b|from\s+celery|@shared_task)",
            re.IGNORECASE,
        )
    else:
        return None

    project_match: re.Match[str] | None = None
    evidence_block = ""
    for candidate in re.finditer(
        r"PROJETO\s+(.+?)\s+—\s+arquivo\s+[^:]+:\n"
        r"(.*?)(?=\n\nPROJETO\s+|\Z)",
        personal_context,
        flags=re.DOTALL,
    ):
        if evidence_pattern.search(candidate.group(2)):
            project_match = candidate
            evidence_block = candidate.group(2)
            break
    if not project_match:
        return (
            f"Eu ainda não tenho evidência local suficiente para afirmar em qual "
            f"projeto utilizei {technology}. Prefiro não inventar essa experiência."
        )

    project = project_match.group(1).strip()
    lowered = evidence_block.casefold()
    if "momento" in normalized:
        return (
            f"Eu consigo confirmar pelo código que utilizei {technology} no projeto "
            f"{project}. Porém, o código indexado não registra em que momento a decisão "
            "foi tomada; eu precisaria dessa informação na memória pessoal para responder "
            "essa parte sem inventar."
        )
    if technology == "Celery":
        uses: list[str] = []
        if "audio" in lowered and ("transcri" in lowered or "recording" in lowered):
            uses.append("processamento e transcrição de gravações de áudio")
        if "reminder" in lowered or "lembrete" in lowered:
            uses.append("envio de lembretes de agenda")
        if "share" in lowered or "send_share_email" in lowered:
            uses.append("notificações de compartilhamento")
        purpose = uses[0] if uses else "execução de tarefas assíncronas"
        return (
            f"Eu utilizei Celery no projeto {project} para {purpose} fora do ciclo "
            "da requisição. O código usa tarefas compartilhadas executadas por "
            "workers, mantendo os processamentos demorados desacoplados da resposta web."
        )
    if technology == "Redis":
        if "redis_url" in lowered and ("services:" in lowered or "redis:7" in lowered):
            return (
                f"Eu utilizei Redis no projeto {project} como serviço de infraestrutura "
                "no ambiente de integração contínua. No código do projeto, o CI sobe "
                "uma instância dedicada do Redis e fornece a conexão pela variável "
                "REDIS_URL para os componentes que dependem dela."
            )
        return (
            f"Eu utilizei Redis no projeto {project} como serviço de infraestrutura "
            "da aplicação. A evidência local mostra a conexão configurada explicitamente "
            "por URL; não vou atribuir a ele uma função que o código indexado não comprove."
        )
    return (
        f"Eu apliquei processamento assíncrono no projeto {project}, retirando tarefas "
        "demoradas do ciclo da requisição e executando-as em workers. A evidência "
        "local mostra tarefas Celery declaradas explicitamente no código do projeto."
    )


def _grounded_professional_experience_answer(
    question: str, personal_context: str
) -> str | None:
    if not _PROFESSIONAL_EXPERIENCE_QUESTION.search(normalize(question)):
        return None
    summary_match = re.search(
        r"RESUMO\s+PROFISSIONAL\s+(.*?)"
        r"(?=\s+COMPET(?:Ê|E)NCIAS\s+T(?:É|E)CNICAS|"
        r"\s+EXPERI(?:Ê|E)NCIA\s+PROFISSIONAL|\n\nDOCUMENTO|\Z)",
        personal_context,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not summary_match:
        return (
            "Eu ainda não tenho um resumo profissional estruturado na minha memória "
            "pessoal. Prefiro não montar uma trajetória com informações incompletas."
        )
    summary = re.sub(r"\s+", " ", summary_match.group(1)).strip()
    summary = re.sub(
        r"^Engenheiro\s+de\s+Software\s+Backend\s+especializado\s+em\s+",
        "Minha experiência profissional está concentrada em desenvolvimento backend, "
        "com foco em ",
        summary,
        flags=re.IGNORECASE,
    )
    summary = re.sub(
        r"^Desenvolvedor\s+Backend\s+especializado\s+em\s+",
        "Minha experiência profissional está concentrada em desenvolvimento backend, "
        "com foco em ",
        summary,
        flags=re.IGNORECASE,
    )
    summary = re.sub(
        r"\bPortfólio\s+com\b", "Meu portfólio inclui", summary, flags=re.IGNORECASE
    )
    if len(summary) > 760:
        summary = summary[:760].rsplit(" ", 1)[0].rstrip(" ,;:") + "."
    return summary
