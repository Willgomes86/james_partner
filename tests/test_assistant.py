from types import SimpleNamespace

from james_partner.assistant import JAMES_INSTRUCTIONS, JamesAssistant
from james_partner.config import Settings


def test_assistant_is_instructed_to_answer_as_the_user() -> None:
    assert "primeira\npessoa do singular" in JAMES_INSTRUCTIONS
    assert "Eu utilizei" in JAMES_INSTRUCTIONS
    assert "não houver evidência" in JAMES_INSTRUCTIONS


def test_project_evidence_is_added_to_response_context() -> None:
    class Responses:
        def __init__(self) -> None:
            self.request = None

        def create(self, **request):
            self.request = request
            return SimpleNamespace(output_text="Eu utilizei Celery no projeto XYZ.")

    responses = Responses()
    assistant = JamesAssistant(Settings(api_key="sk-" + "x" * 30))
    assistant._client = SimpleNamespace(responses=responses)

    answer = assistant.answer(
        "Onde utilizei Celery?",
        "",
        meeting=False,
        personal_context="PROJETO XYZ — tasks.py: from celery import shared_task",
        technical_context="Celery workers execute queued tasks.",
    )

    assert answer.startswith("Eu utilizei")
    assert "PROJETO XYZ" in responses.request["input"]
    assert "Celery workers" in responses.request["input"]
