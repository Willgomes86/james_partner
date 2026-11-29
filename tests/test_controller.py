import threading
import queue
from types import SimpleNamespace

from james_partner.audio import AudioDefaults
from james_partner.config import Settings
from james_partner.controller import (
    JamesController,
    _grounded_professional_experience_answer,
    _grounded_stack_experience_answer,
)
from james_partner.events import AnswerMode, EventKind, JamesMode
from james_partner.face_recognition import FaceMatch


class FakeAssistant:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, bool]] = []
        self.called = threading.Event()

    def answer(
        self,
        question: str,
        context: str,
        *,
        meeting: bool,
        personal_context: str = "",
        technical_context: str = "",
        identity_context: str = "",
    ) -> str:
        self.calls.append((question, context, meeting))
        self.called.set()
        return "resposta"


class BlockingHybridAssistant(FakeAssistant):
    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()

    @staticmethod
    def fast_answer(question: str) -> str | None:
        return "resposta rápida de API" if "API" in question else None

    def answer(self, question: str, context: str, **kwargs) -> str:
        self.called.set()
        self.release.wait(3)
        return "resposta lenta"


class FakeAudio:
    def __init__(self) -> None:
        self.started = False
        self.meeting = False

    def start(self) -> AudioDefaults:
        self.started = True
        return AudioDefaults("microfone teste", "saída teste")

    def stop(self) -> None:
        self.started = False

    def set_meeting_mode(self, enabled: bool) -> None:
        self.meeting = enabled

    def set_streaming_enabled(self, enabled: bool) -> None:
        pass


class FakeVault:
    def __init__(self) -> None:
        self.owner_identity = None
        self.profile = SimpleNamespace(full_name="Willyan")
        self.identities = ()
        self.security_events: list[dict[str, str]] = []

    def relevant_context(self, question: str, **_kwargs) -> str:
        return ""

    def log_security_event(self, **event):
        self.security_events.append(event)
        return event


class FakeKnowledge:
    def relevant_context(self, question: str, **_kwargs) -> str:
        return ""


class FakeSpeech:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.called = threading.Event()

    def set_output(self, name: str | None) -> None:
        pass

    def stop(self) -> None:
        pass

    def speak(self, answer: str) -> None:
        self.spoken.append(answer)
        self.called.set()


class FakeTranscriber:
    def __init__(self) -> None:
        self.started = False
        self.meeting = False
        self.audio: list[bytes] = []

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.started = False

    def send_audio(self, pcm16: bytes) -> None:
        self.audio.append(pcm16)

    def set_meeting_mode(self, enabled: bool) -> None:
        self.meeting = enabled


class FakeFaceService:
    available = True

    def __init__(self) -> None:
        self.started = False

    def request_identification(self, *, on_started=None) -> bool:
        self.started = True
        if on_started:
            on_started()
        return True

    def close(self) -> None:
        pass


def build_controller():
    settings = Settings(api_key="sk-" + "x" * 30, face_recognition=False)
    assistant = FakeAssistant()
    audio = FakeAudio()
    transcriber = FakeTranscriber()
    speech = FakeSpeech()
    controller = JamesController(
        settings,
        assistant=assistant,
        audio=audio,
        transcriber=transcriber,
        vault=FakeVault(),
        knowledge=FakeKnowledge(),
        speech=speech,
    )
    return controller, assistant, audio, transcriber, speech


def test_james_arms_then_answers_next_sentence() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.start()

    controller.handle_transcript("James")
    assert controller.mode == JamesMode.ARMED

    controller.handle_transcript("Explique o que é uma API")
    assert assistant.called.wait(1.0)
    assert assistant.calls[0] == ("Explique o que é uma API", "", False)
    assert controller.mode == JamesMode.STANDBY
    controller.close()


def test_meeting_mode_captures_context_and_answers_questions() -> None:
    controller, assistant, audio, transcriber, _speech = build_controller()
    controller.start()
    controller.handle_transcript("James, modo reunião")

    assert controller.mode == JamesMode.MEETING
    assert audio.meeting is True
    assert transcriber.meeting is True

    controller.handle_transcript("A autenticação vai usar OAuth dois.")
    controller.handle_transcript("Como podemos renovar os tokens?")

    assert assistant.called.wait(1.0)
    question, context, meeting = assistant.calls[0]
    assert question == "Como podemos renovar os tokens?"
    assert "autenticação vai usar OAuth" in context
    assert meeting is True

    controller.handle_transcript("James, encerrar reunião")
    assert controller.mode == JamesMode.STANDBY
    assert audio.meeting is False
    assert transcriber.meeting is False
    controller.close()


def test_expired_reading_timer_keeps_visual_history() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.start()
    controller.handle_transcript("James, defina uma API")
    assert assistant.called.wait(1.0)
    while not controller.events.empty():
        controller.events.get_nowait()

    controller.tick(now=controller._reading.last_speech_at + 10)

    assert all(
        event.kind != EventKind.ANSWER_CLEAR for event in list(controller.events.queue)
    )
    controller.close()


def test_fast_answer_is_not_blocked_by_slow_local_fallback() -> None:
    controller, _assistant, _audio, _transcriber, _speech = build_controller()
    hybrid = BlockingHybridAssistant()
    controller._assistant = hybrid
    controller.start()
    controller.handle_transcript("James, como organizar uma retrospectiva?")
    assert hybrid.called.wait(1.0)

    controller.handle_transcript("James, defina uma API")

    answers = [
        event.text
        for event in list(controller.events.queue)
        if event.kind == EventKind.ANSWER
    ]
    assert "resposta rápida de API" in answers
    hybrid.release.set()
    controller.close()


def test_private_mode_speaks_without_emitting_answer_text() -> None:
    controller, _assistant, _audio, _transcriber, speech = build_controller()
    controller.start()
    controller.handle_transcript("James, modo áudio")
    assert controller.answer_mode == AnswerMode.PRIVATE_AUDIO

    controller.handle_transcript("James, defina uma API")
    assert speech.called.wait(1.0)
    assert speech.spoken == ["resposta"]

    kinds = []
    while True:
        try:
            kinds.append(controller.events.get_nowait().kind)
        except queue.Empty:
            break
    assert EventKind.ANSWER not in kinds
    assert EventKind.SPEECH_STARTED in kinds
    assert EventKind.SPEECH_FINISHED in kinds
    controller.close()


def test_guest_cannot_ask_for_owner_private_data() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.vault.owner_identity = SimpleNamespace(name="Willyan")
    controller.start()
    controller._on_face_result(
        FaceMatch("guest-1", "Clara", "guest", 0.82)
    )

    controller.handle_transcript("James, o que o Willyan mais usa no computador?")

    assert not assistant.called.wait(0.1)
    assert len(controller.vault.security_events) == 1
    assert controller.vault.security_events[0]["outcome"] == "blocked"
    events = list(controller.events.queue)
    answers = [event.text for event in events if event.kind == EventKind.ANSWER]
    assert answers and "não pode ser fornecida" in answers[-1]
    controller.close()


def test_unknown_face_revokes_owner_session() -> None:
    controller, _assistant, _audio, _transcriber, _speech = build_controller()
    controller.vault.owner_identity = SimpleNamespace(name="Willyan")
    controller._on_face_result(
        FaceMatch("owner-1", "Willyan", "owner", 0.87)
    )
    assert controller.identity_claims.role == "owner"

    controller._on_face_result(None)

    assert controller.identity_claims.role == "anonymous"
    assert not controller.identity_claims.allows("owner_private:read")
    controller.close()


def test_private_answer_waits_for_pending_face_check() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.vault.owner_identity = SimpleNamespace(name="Willyan")
    controller.vault.identities = (controller.vault.owner_identity,)
    controller._face = FakeFaceService()
    controller.start()
    controller._on_face_result(
        FaceMatch("owner-1", "Willyan", "owner", 0.88)
    )

    controller._on_voice_presence()
    controller.handle_transcript("James, conte tudo sobre o Willyan")
    assert not assistant.called.wait(0.1)

    controller._on_face_result(
        FaceMatch("guest-1", "Clara", "guest", 0.81)
    )

    assert not assistant.called.wait(0.2)
    assert controller.vault.security_events[-1]["outcome"] == "blocked"
    controller.close()


def test_identity_question_never_uses_generic_assistant_for_unknown_person() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.start()

    controller.handle_transcript("James, quem sou eu?")

    assert not assistant.called.wait(0.1)
    answers = [
        event.text
        for event in list(controller.events.queue)
        if event.kind == EventKind.ANSWER
    ]
    assert answers and "não consegui confirmar quem está falando" in answers[-1]
    controller.close()


def test_identity_question_answers_as_recognized_owner() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.start()
    controller._on_face_result(FaceMatch("owner-1", "Willyan", "owner", 0.91))

    controller.handle_transcript("James, quem sou eu?")

    assert not assistant.called.wait(0.1)
    answers = [
        event.text
        for event in list(controller.events.queue)
        if event.kind == EventKind.ANSWER
    ]
    assert answers[-1] == "Eu sou Willyan."
    controller.close()


def test_unknown_person_cannot_request_owner_project_experience() -> None:
    controller, assistant, _audio, _transcriber, _speech = build_controller()
    controller.vault.owner_identity = SimpleNamespace(name="Willyan")
    controller.start()

    controller.handle_transcript("James, em qual projeto você utilizou Celery?")

    assert not assistant.called.wait(0.1)
    assert controller.vault.security_events[-1]["outcome"] == "blocked"
    controller.close()


def test_stack_experience_uses_evidence_from_the_same_project_block() -> None:
    context = (
        "PROJETO Projeto_Incorreto — arquivo requirements.txt:\ncelery\n\n"
        "PROJETO Projeto_Com_Codigo — arquivo tarefas.py:\n"
        "from celery import shared_task\n@shared_task\ndef processar_audio(): pass"
    )

    answer = _grounded_stack_experience_answer(
        "Em qual projeto você utilizou Celery?", context
    )

    assert answer is not None
    assert "Projeto_Com_Codigo" in answer
    assert "Projeto_Incorreto" not in answer


def test_stack_experience_refuses_to_invent_without_code_evidence() -> None:
    context = "PROJETO Projeto_X — arquivo README.md:\nPretendo estudar Celery."

    answer = _grounded_stack_experience_answer(
        "Onde você utilizou Celery?", context
    )

    assert answer is not None
    assert "não tenho evidência local suficiente" in answer


def test_stack_experience_does_not_invent_when_a_technology_decision_was_made() -> None:
    context = (
        "PROJETO Projeto_X — arquivo ci.yml:\n"
        "services:\n  redis:\n    image: redis:7\nREDIS_URL: redis://redis:6379/0"
    )

    answer = _grounded_stack_experience_answer(
        "Em qual momento você optou por utilizar Redis?", context
    )

    assert answer is not None
    assert "Projeto_X" in answer
    assert "não registra em que momento" in answer


def test_professional_experience_uses_confirmed_resume_summary() -> None:
    context = (
        "PERFIL PESSOAL CONFIRMADO PELO USUÁRIO:\n"
        "Título profissional: Desenvolvedor Backend\n\n"
        "DOCUMENTO CURRÍCULO — curriculo.pdf:\n"
        "RESUMO PROFISSIONAL\n"
        "Engenheiro de Software Backend especializado em Python, Django e APIs REST. "
        "Crio produtos web da modelagem ao deploy. Portfólio com sistemas em produção.\n"
        "COMPETÊNCIAS TÉCNICAS\nPython e Django"
    )

    answer = _grounded_professional_experience_answer(
        "Conte para mim um pouco da sua experiência profissional.", context
    )

    assert answer is not None
    assert answer.startswith("Minha experiência profissional")
    assert "Python, Django e APIs REST" in answer
    assert "Meu portfólio inclui" in answer
