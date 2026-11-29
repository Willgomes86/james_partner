import json

from james_partner.config import Settings
from james_partner.transcription import RealtimeTranscriber, _friendly_api_error


def test_realtime_session_uses_pcm_vad_and_james_keyword() -> None:
    settings = Settings(api_key="sk-" + "x" * 30)
    transcriber = RealtimeTranscriber(
        settings,
        on_partial=lambda _text: None,
        on_transcript=lambda _text: None,
        on_status=lambda _text: None,
        on_error=lambda _text: None,
    )

    event = transcriber.session_update_event()
    audio_input = event["session"]["audio"]["input"]

    assert event["session"]["type"] == "transcription"
    assert audio_input["format"] == {"type": "audio/pcm", "rate": 24_000}
    assert audio_input["transcription"]["model"] == "gpt-live-transcribe"
    assert "James" in audio_input["transcription"]["keywords"]
    assert audio_input["turn_detection"]["type"] == "server_vad"


def test_quota_error_is_actionable_and_stops_reconnect() -> None:
    errors: list[str] = []
    statuses: list[str] = []
    transcriber = RealtimeTranscriber(
        Settings(api_key="sk-" + "x" * 30),
        on_partial=lambda _text: None,
        on_transcript=lambda _text: None,
        on_status=statuses.append,
        on_error=errors.append,
    )

    transcriber._handle_message(
        None,
        json.dumps(
            {
                "type": "error",
                "error": {
                    "type": "insufficient_quota",
                    "code": "insufficient_quota",
                    "message": "You exceeded your current quota.",
                },
            }
        ),
    )
    transcriber._handle_close(None, 1005, "insufficient_quota")

    assert transcriber._fatal_error.is_set()
    assert "falta de saldo/quota" in errors[-1]
    assert not statuses


def test_unknown_connection_error_remains_retryable() -> None:
    message, fatal = _friendly_api_error("falha temporária de rede")

    assert not fatal
    assert "falha temporária" in message
