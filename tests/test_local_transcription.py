import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from james_partner.local_transcription import (
    LocalWhisperTranscriber,
    _clean_transcript,
    _correct_recurring_transcription_errors,
    _pcm_level_db,
    _write_resampled_wave,
)
from james_partner.config import Settings
from james_partner.commands import looks_like_question


def test_local_audio_level_distinguishes_speech_from_silence() -> None:
    silence = np.zeros(2_400, dtype="<i2").tobytes()
    speech = np.full(2_400, 8_000, dtype="<i2").tobytes()

    assert _pcm_level_db(silence) == -80.0
    assert _pcm_level_db(speech) > -20.0


def test_audio_is_resampled_to_whisper_rate(tmp_path: Path) -> None:
    source = (np.sin(np.linspace(0, 20, 24_000)) * 10_000).astype("<i2").tobytes()
    target = tmp_path / "question.wav"

    _write_resampled_wave(target, source, source_rate=24_000, target_rate=16_000)

    with wave.open(str(target), "rb") as audio:
        assert audio.getframerate() == 16_000
        assert audio.getnframes() == 16_000


def test_whisper_noise_markers_are_removed() -> None:
    assert _clean_transcript(" [Música] Como funciona uma API? ") == "Como funciona uma API?"


@pytest.mark.parametrize(
    ("transcript", "expected"),
    [
        ("James, ok, é HEDS.", "James, o que é Redis?"),
        ("James, okay, heads.", "James, o que é Redis?"),
        ("James Clear Reds,", "James Clear Redis,"),
        ("James, Django, MRDS,", "James, Django, Redis,"),
        ("Defino mapei.", "Defina uma API."),
        ("James, quençou eu.", "James, quem sou eu?"),
        ("O la James.", "Olá James."),
        ("James, PSOEU. James, PSOEU.", "James, quem sou eu?"),
        ("James, game screen soyu.", "James, quem sou eu?"),
        ("James Khe Redis.", "James o que é Redis?"),
        ("James, O que é Ribac?", "James, O que é RBAC?"),
        ("James, ok, rbac.", "James, o que é RBAC?"),
        (
            "James, ok, postgreSQL. James, ok, postgreSQL.",
            "James, o que é PostgreSQL?",
        ),
        (
            "Com você analisa uma lente dona consulta do banco de dados.",
            "Como você analisa uma lentidão na consulta do banco de dados.",
        ),
        (
            "Como você analisa uma lente dão na consulta do banco de dados?",
            "Como você analisa uma lentidão na consulta do banco de dados?",
        ),
        (
            "Seixe para mim um exemplo onde você o utilizou celeri.",
            "Cite para mim um exemplo onde você utilizou Celery.",
        ),
        (
            "Sete um exemplo onde foi necessário utilizar Celery.",
            "Cite um exemplo onde foi necessário utilizar Celery.",
        ),
        ("Definam mapei.", "Defina uma API."),
        (
            "Como é feito um apliamento de micro-serivistas?",
            "Como é feito um mapeamento de um microsserviço?",
        ),
        ("Onde você utilizo o Celery?", "Onde você utilizou Celery?"),
        (
            "Com o projeto pessoal você chegou a utilizar o Celery.",
            "Em qual projeto pessoal você chegou a utilizar o Celery?",
        ),
        (
            "Com momento, você optou por utilizar Redis.",
            "Em qual momento você optou por utilizar Redis?",
        ),
        (
            "Enquanto você optou em utilizar Redis.",
            "Em qual momento você optou por utilizar Redis?",
        ),
        (
            "Onde você utilizou o modelo da cincronos?",
            "Onde você utilizou modelos assíncronos?",
        ),
    ],
)
def test_recurring_ptbr_model_errors_are_corrected(
    transcript: str, expected: str
) -> None:
    assert _correct_recurring_transcription_errors(transcript) == expected


@pytest.mark.parametrize(
    "transcript",
    [
        "Com o projeto pessoal você chegou a utilizar o Celery.",
        "Com momento, você optou por utilizar Redis.",
        "Enquanto você optou em utilizar Redis.",
    ],
)
def test_corrected_meeting_mishears_are_detected_as_questions(
    transcript: str,
) -> None:
    assert looks_like_question(_clean_transcript(transcript))


def test_short_questions_use_fast_model_and_long_meeting_turns_use_base(
    tmp_path: Path, monkeypatch
) -> None:
    settings = Settings(data_dir=tmp_path)
    settings.local_whisper_executable.parent.mkdir(parents=True)
    settings.local_whisper_executable.touch()
    settings.local_whisper_model.parent.mkdir(parents=True, exist_ok=True)
    settings.local_whisper_model.touch()
    settings.local_whisper_fast_model.touch()
    commands: list[list[str]] = []

    def fake_run(command, **_kwargs):
        commands.append(command)
        output_prefix = Path(command[command.index("-of") + 1])
        output_prefix.with_suffix(".txt").write_text(
            "James, defina uma API.", encoding="utf-8"
        )
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr("james_partner.local_transcription.subprocess.run", fake_run)
    transcriber = LocalWhisperTranscriber(
        settings,
        on_partial=lambda _text: None,
        on_transcript=lambda _text: None,
        on_status=lambda _text: None,
        on_error=lambda _text: None,
    )
    transcriber._cache_dir.mkdir(parents=True)

    transcriber._transcribe(np.zeros(24_000, dtype="<i2").tobytes())
    transcriber.set_meeting_mode(True)
    transcriber._transcribe(np.zeros(24_000 * 9, dtype="<i2").tobytes())

    assert str(settings.local_whisper_fast_model) in commands[0]
    assert str(settings.local_whisper_model) in commands[1]
    assert commands[0][commands[0].index("-ac") + 1] == "768"
    assert "--prompt" in commands[0]
