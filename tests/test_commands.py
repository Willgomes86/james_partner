import pytest

from james_partner.commands import (
    CommandAction,
    CommandParser,
    looks_like_question,
    normalize,
)


@pytest.fixture
def parser() -> CommandParser:
    return CommandParser("James")


def test_normalize_removes_accents_and_extra_spaces() -> None:
    assert normalize("  Reunião   possível? ") == "reuniao possivel?"


def test_wake_word_arms_when_said_alone(parser: CommandParser) -> None:
    assert parser.parse("James.").action == CommandAction.ARM


def test_direct_question_after_wake_word(parser: CommandParser) -> None:
    command = parser.parse("James, descreva uma API de forma simples.")
    assert command.action == CommandAction.ASK
    assert command.query == "descreva uma API de forma simples."


@pytest.mark.parametrize("wake_variant", ["Jeimes", "Jeymes", "Jamis"])
def test_common_transcription_variants_still_activate_james(
    parser: CommandParser, wake_variant: str
) -> None:
    command = parser.parse(f"{wake_variant}, defina uma API")

    assert command.action == CommandAction.ASK
    assert command.query == "defina uma API"


def test_next_utterance_is_request_when_armed(parser: CommandParser) -> None:
    command = parser.parse("O que é autenticação OAuth?", armed=True)
    assert command.action == CommandAction.ASK
    assert command.query == "O que é autenticação OAuth?"


@pytest.mark.parametrize(
    "phrase",
    [
        "James, modo reunião",
        "James, iniciar reunião",
        "James, ativar modo meeting",
    ],
)
def test_enter_meeting_commands(parser: CommandParser, phrase: str) -> None:
    assert parser.parse(phrase).action == CommandAction.ENTER_MEETING


@pytest.mark.parametrize(
    "phrase",
    [
        "James, encerrar reunião",
        "James, sair do modo reunião",
        "James, modo normal",
    ],
)
def test_exit_meeting_commands(parser: CommandParser, phrase: str) -> None:
    assert parser.parse(phrase).action == CommandAction.EXIT_MEETING


def test_unrelated_speech_is_ignored(parser: CommandParser) -> None:
    assert parser.parse("Vamos revisar a API depois.").action == CommandAction.NONE


@pytest.mark.parametrize("phrase", ["James, modo áudio", "James, usar headset"])
def test_private_audio_commands(parser: CommandParser, phrase: str) -> None:
    assert parser.parse(phrase).action == CommandAction.SET_AUDIO


@pytest.mark.parametrize("phrase", ["James, modo tela", "James, resposta visual"])
def test_visual_commands(parser: CommandParser, phrase: str) -> None:
    assert parser.parse(phrase).action == CommandAction.SET_VISUAL


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Como podemos resolver esse problema", True),
        ("Qual é o prazo?", True),
        ("Defina uma API REST", True),
        ("Define uma API REST", True),
        ("Explique como o Celery usa o Redis", True),
        ("Fale sobre sua experiência com Django", True),
        ("Precisamos revisar o prazo amanhã.", False),
        ("Tudo bem?", False),
    ],
)
def test_question_detection(text: str, expected: bool) -> None:
    assert looks_like_question(text) is expected
