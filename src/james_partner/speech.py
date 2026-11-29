from __future__ import annotations

import re
import threading
from typing import Callable

import numpy as np
from openai import OpenAI

from james_partner.config import Settings


def speech_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^]]*]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^]]+)]\([^)]*\)", r"\1", text)
    text = re.sub(r"^[#>*+-]+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_~]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def pcm16_to_float(raw: bytes, channels: int) -> np.ndarray:
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels <= 1:
        return samples.reshape(-1, 1)
    return np.repeat(samples.reshape(-1, 1), channels, axis=1)


class PrivateSpeech:
    """Speaks OpenAI TTS PCM only through the selected Windows output."""

    def __init__(
        self,
        settings: Settings,
        *,
        client=None,
        on_started: Callable[[], None] | None = None,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        self._settings = settings
        self._client = client or (
            None if settings.uses_local else OpenAI(api_key=settings.api_key)
        )
        self._output_name = settings.private_speaker_name
        self._on_started = on_started or (lambda: None)
        self._on_finished = on_finished or (lambda: None)
        self._stop = threading.Event()
        self._lock = threading.RLock()

    @staticmethod
    def list_output_names() -> list[str]:
        import soundcard as sc

        speakers = list(sc.all_speakers())
        default = sc.default_speaker()
        ordered = ([default] if default else []) + speakers
        return list(dict.fromkeys(speaker.name for speaker in ordered))

    @property
    def output_name(self) -> str | None:
        return self._output_name

    def set_output(self, name: str | None) -> None:
        self._output_name = name.strip() if name else None

    def stop(self) -> None:
        self._stop.set()

    def speak(self, answer: str) -> None:
        with self._lock:
            self._stop.clear()
            self._on_started()
            try:
                text = speech_text(answer)
                if not text:
                    return
                if self._client is None:
                    raise RuntimeError(
                        "O modo de voz privada local ainda não está habilitado. "
                        "Use Resposta: Tela no modo gratuito."
                    )
                speaker = self._find_speaker()
                if speaker is None:
                    raise RuntimeError("Nenhuma saída de áudio privada foi encontrada.")
                channels = max(1, int(getattr(speaker, "channels", 2)))
                with self._client.audio.speech.with_streaming_response.create(
                    model=self._settings.tts_model,
                    voice=self._settings.tts_voice,
                    input=text,
                    instructions=(
                        "Fale em português brasileiro, com voz natural, clara, discreta e "
                        "ritmo um pouco acima do normal. Esta é uma resposta privada em fone."
                    ),
                    response_format="pcm",
                ) as response:
                    with speaker.player(
                        samplerate=24_000,
                        channels=list(range(channels)),
                        blocksize=4_096,
                    ) as player:
                        remainder = b""
                        for chunk in response.iter_bytes(chunk_size=8_192):
                            if self._stop.is_set():
                                break
                            data = remainder + chunk
                            aligned = len(data) - (len(data) % 2)
                            remainder = data[aligned:]
                            if aligned:
                                player.play(pcm16_to_float(data[:aligned], channels))
            finally:
                self._on_finished()

    def _find_speaker(self):
        import soundcard as sc

        speakers = list(sc.all_speakers())
        requested = self._output_name
        if not requested:
            raise RuntimeError(
                "Selecione explicitamente um headset em Saída privada. "
                "Nada foi reproduzido nem exibido."
            )
        needle = requested.casefold()
        for speaker in speakers:
            if speaker.name.casefold() == needle:
                return speaker
        for speaker in speakers:
            if needle in speaker.name.casefold() or speaker.name.casefold() in needle:
                return speaker
        raise RuntimeError(
            f'A saída privada "{requested}" não está disponível. Nada foi exibido na tela.'
        )
