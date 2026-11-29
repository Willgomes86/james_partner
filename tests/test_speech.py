import numpy as np
from types import SimpleNamespace

from james_partner.config import Settings
from james_partner.speech import PrivateSpeech, pcm16_to_float, speech_text


def test_pcm_is_converted_and_duplicated_for_stereo() -> None:
    raw = np.array([-32768, 0, 32767], dtype="<i2").tobytes()
    audio = pcm16_to_float(raw, 2)

    assert audio.shape == (3, 2)
    assert np.allclose(audio[:, 0], audio[:, 1])
    assert audio[0, 0] == -1.0


def test_markdown_is_removed_before_speech() -> None:
    assert speech_text("## Resposta\nUse **FastAPI** e [docs](https://x.test).") == (
        "Resposta Use FastAPI e docs."
    )


def test_private_speech_streams_pcm_to_selected_output() -> None:
    class Context:
        def __init__(self, value) -> None:
            self.value = value

        def __enter__(self):
            return self.value

        def __exit__(self, *_args) -> None:
            pass

    class Response:
        def iter_bytes(self, chunk_size: int):
            assert chunk_size == 8_192
            yield np.array([0, 16_000], dtype="<i2").tobytes()

    class Creator:
        def __init__(self) -> None:
            self.request = None

        def create(self, **kwargs):
            self.request = kwargs
            return Context(Response())

    class Player:
        def __init__(self) -> None:
            self.audio = []

        def play(self, audio) -> None:
            self.audio.append(audio)

    class Speaker:
        channels = 2

        def __init__(self) -> None:
            self.output = Player()

        def player(self, **_kwargs):
            return Context(self.output)

    creator = Creator()
    client = SimpleNamespace(
        audio=SimpleNamespace(
            speech=SimpleNamespace(
                with_streaming_response=creator,
            )
        )
    )
    speaker = Speaker()
    private = PrivateSpeech(Settings(api_key="sk-" + "x" * 30), client=client)
    private.set_output("Headset teste")
    private._find_speaker = lambda: speaker  # type: ignore[method-assign]

    private.speak("**Resposta privada**")

    assert creator.request["response_format"] == "pcm"
    assert creator.request["voice"] == "cedar"
    assert speaker.output.audio[0].shape == (2, 2)
