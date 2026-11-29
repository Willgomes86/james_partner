from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Callable

import numpy as np
import numpy.typing as npt

FloatAudio = npt.NDArray[np.float32]


@dataclass(frozen=True, slots=True)
class AudioDefaults:
    microphone: str
    speaker: str


def float_audio_to_pcm16(audio: npt.ArrayLike) -> bytes:
    values = np.asarray(audio, dtype=np.float32)
    clipped = np.clip(values, -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


def audio_level_db(audio: npt.ArrayLike) -> float:
    values = np.asarray(audio, dtype=np.float32)
    if values.size == 0:
        return -80.0
    rms = float(np.sqrt(np.mean(np.square(values), dtype=np.float64)))
    if rms <= 1e-8:
        return -80.0
    return max(-80.0, min(0.0, 20.0 * math.log10(rms)))


def _to_mono(audio: npt.ArrayLike, frame_count: int) -> FloatAudio:
    values = np.asarray(audio, dtype=np.float32)
    if values.size == 0:
        mono = np.zeros(0, dtype=np.float32)
    elif values.ndim == 1:
        mono = values
    else:
        mono = values.mean(axis=1, dtype=np.float32)

    if mono.size < frame_count:
        mono = np.pad(mono, (0, frame_count - mono.size))
    elif mono.size > frame_count:
        mono = mono[:frame_count]
    return np.ascontiguousarray(mono, dtype=np.float32)


class _PortAudioRecorder:
    def __init__(
        self,
        kind: str,
        device: dict,
        sample_rate: int,
        chunk_frames: int,
        on_chunk: Callable[[str, FloatAudio], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.kind = kind
        self.device = device
        self.sample_rate = sample_rate
        self.chunk_frames = chunk_frames
        self.on_chunk = on_chunk
        self.on_error = on_error
        self._stop = threading.Event()
        self._stream = None
        self._manager = None
        self._stream_lock = threading.RLock()

    def start(self) -> None:
        import pyaudiowpatch as pyaudio

        with self._stream_lock:
            if self._stream is not None:
                return
        self._stop.clear()
        manager = pyaudio.PyAudio()
        native_rate = int(self.device["defaultSampleRate"])
        channels = max(1, min(2, int(self.device["maxInputChannels"])))
        native_frames = max(
            1, round(self.chunk_frames * native_rate / self.sample_rate)
        )

        def callback(in_data, _frame_count, _time_info, _status):
            if self._stop.is_set():
                return (None, pyaudio.paComplete)
            try:
                chunk = _pcm_to_mono_float(
                    in_data,
                    channels=channels,
                    target_frames=self.chunk_frames,
                )
                self.on_chunk(self.kind, chunk)
            except Exception as exc:  # PortAudio must not swallow callback failures
                if not self._stop.is_set():
                    self.on_error(f"Falha no áudio {self.kind}: {exc}")
                return (None, pyaudio.paAbort)
            return (None, pyaudio.paContinue)

        try:
            stream = manager.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=native_rate,
                input=True,
                input_device_index=int(self.device["index"]),
                frames_per_buffer=native_frames,
                stream_callback=callback,
                start=True,
            )
        except Exception as exc:
            manager.terminate()
            raise RuntimeError(
                f"Não consegui abrir o áudio {self.kind}: {exc}"
            ) from exc
        with self._stream_lock:
            self._manager = manager
            self._stream = stream

    def stop(self) -> None:
        self._stop.set()
        with self._stream_lock:
            stream = self._stream
            manager = self._manager
            self._stream = None
            self._manager = None
        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        if manager is not None:
            manager.terminate()


def _pcm_to_mono_float(
    raw: bytes, *, channels: int, target_frames: int
) -> FloatAudio:
    values = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1 and values.size >= channels:
        usable = values.size - values.size % channels
        values = values[:usable].reshape(-1, channels).mean(axis=1, dtype=np.float32)
    if values.size == 0:
        return np.zeros(target_frames, dtype=np.float32)
    if values.size != target_frames:
        source_points = np.arange(values.size, dtype=np.float64)
        target_points = np.linspace(0, values.size - 1, target_frames)
        values = np.interp(target_points, source_points, values).astype(np.float32)
    return np.ascontiguousarray(values, dtype=np.float32)


class AudioCaptureManager:
    """Captures microphone and optionally the default speaker loopback.

    The microphone is the timing source. In meeting mode, the most recent
    speaker chunk is mixed with it before streaming to transcription.
    """

    def __init__(
        self,
        *,
        sample_rate: int,
        chunk_frames: int,
        microphone_name: str | None,
        speaker_name: str | None,
        on_pcm: Callable[[bytes], None],
        on_level: Callable[[float], None],
        on_error: Callable[[str], None],
        on_voice_presence: Callable[[], None] | None = None,
        voice_presence_db: float = -42.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.chunk_frames = chunk_frames
        self.microphone_name = microphone_name
        self.speaker_name = speaker_name
        self.on_pcm = on_pcm
        self.on_level = on_level
        self.on_error = on_error
        self.on_voice_presence = on_voice_presence or (lambda: None)
        self.voice_presence_db = voice_presence_db
        self._microphone: _PortAudioRecorder | None = None
        self._speaker: _PortAudioRecorder | None = None
        self._meeting = False
        self._latest_speaker: tuple[float, FloatAudio] | None = None
        self._streaming_enabled = True
        self._last_presence_signal = 0.0
        self._lock = threading.RLock()

    @staticmethod
    def describe_defaults() -> AudioDefaults:
        import pyaudiowpatch as pyaudio

        manager = pyaudio.PyAudio()
        try:
            microphone = AudioCaptureManager._find_microphone(manager, None)
            speaker = AudioCaptureManager._find_speaker(manager, None)
            return AudioDefaults(
                microphone=str(microphone["name"]) if microphone else "não encontrado",
                speaker=str(speaker["name"]) if speaker else "não encontrado",
            )
        finally:
            manager.terminate()

    def start(self) -> AudioDefaults:
        import pyaudiowpatch as pyaudio

        manager = pyaudio.PyAudio()
        try:
            microphone = self._find_microphone(manager, self.microphone_name)
            speaker = self._find_speaker(manager, self.speaker_name)
        finally:
            manager.terminate()
        if microphone is None:
            raise RuntimeError("Nenhum microfone foi encontrado no Windows.")

        self._microphone = _PortAudioRecorder(
            "microfone",
            microphone,
            self.sample_rate,
            self.chunk_frames,
            self._on_source_chunk,
            self.on_error,
        )
        self._microphone.start()
        return AudioDefaults(
            microphone=str(microphone["name"]),
            speaker=str(speaker["name"]) if speaker else "não encontrado",
        )

    def stop(self) -> None:
        with self._lock:
            microphone, speaker = self._microphone, self._speaker
            self._microphone = None
            self._speaker = None
            self._meeting = False
            self._latest_speaker = None
        if speaker:
            speaker.stop()
        if microphone:
            microphone.stop()

    def set_meeting_mode(self, enabled: bool) -> None:
        with self._lock:
            if enabled == self._meeting:
                return
            self._meeting = enabled

        if enabled:
            self._start_speaker_loopback()
        else:
            with self._lock:
                speaker = self._speaker
                self._speaker = None
                self._latest_speaker = None
            if speaker:
                speaker.stop()

    def set_streaming_enabled(self, enabled: bool) -> None:
        """Pause transcription streaming without releasing audio devices."""
        with self._lock:
            self._streaming_enabled = enabled

    def _start_speaker_loopback(self) -> None:
        import pyaudiowpatch as pyaudio

        manager = pyaudio.PyAudio()
        try:
            speaker = self._find_speaker(manager, self.speaker_name)
            loopback = self._find_loopback(manager, speaker) if speaker else None
        finally:
            manager.terminate()
        if speaker is None:
            self.on_error(
                "Saída de áudio não encontrada; reunião continuará só com o microfone."
            )
            return
        if loopback is None:
            self.on_error(
                "Loopback do Windows não encontrado; reunião continuará só com o microfone."
            )
            return

        recorder = _PortAudioRecorder(
            "computador",
            loopback,
            self.sample_rate,
            self.chunk_frames,
            self._on_source_chunk,
            self.on_error,
        )
        try:
            recorder.start()
        except Exception as exc:
            self.on_error(f"Loopback do fone não abriu: {exc}")
            return
        with self._lock:
            if self._meeting:
                self._speaker = recorder
                return
        recorder.stop()

    def _on_source_chunk(self, kind: str, chunk: FloatAudio) -> None:
        if kind == "computador":
            with self._lock:
                self._latest_speaker = (time.monotonic(), chunk)
            return

        microphone_level = audio_level_db(chunk)
        now = time.monotonic()
        if (
            microphone_level >= self.voice_presence_db
            and now - self._last_presence_signal >= 2.5
        ):
            self._last_presence_signal = now
            self.on_voice_presence()

        with self._lock:
            speaker = self._latest_speaker if self._meeting else None
            streaming_enabled = self._streaming_enabled

        mixed = chunk
        if speaker and time.monotonic() - speaker[0] < 0.35:
            # Average instead of adding so simultaneous voices do not clip.
            mixed = (chunk + speaker[1]) * 0.5

        self.on_level(audio_level_db(mixed))
        if streaming_enabled:
            self.on_pcm(float_audio_to_pcm16(mixed))

    @staticmethod
    def _find_microphone(manager, configured_name: str | None):
        import pyaudiowpatch as pyaudio

        devices = [
            dict(device)
            for device in manager.get_device_info_generator()
            if int(device["maxInputChannels"]) > 0
            and not bool(device.get("isLoopbackDevice", False))
        ]
        if not devices:
            return None

        def score(device: dict) -> int:
            name = str(device["name"]).casefold()
            host = manager.get_host_api_info_by_index(int(device["hostApi"]))
            value = 50 if int(host["type"]) == pyaudio.paWASAPI else 0
            if any(term in name for term in ("camera", "webcam", "usb2.0")):
                value -= 100
            if any(term in name for term in ("fone", "headset", "headphone")):
                value += 40
            if "high definition audio" in name:
                value += 30
            if any(term in name for term in ("mapeador", "primário", "primary")):
                value -= 30
            return value

        if configured_name:
            matches = AudioCaptureManager._name_matches(devices, configured_name)
            if matches:
                # Windows lists the same physical device through several APIs.
                # WASAPI is the reliable choice for PyAudioWPatch.
                return max(matches, key=score)
        return max(devices, key=score)

    @staticmethod
    def _find_speaker(manager, configured_name: str | None):
        import pyaudiowpatch as pyaudio

        devices = [
            dict(device)
            for device in manager.get_device_info_generator()
            if int(device["maxOutputChannels"]) > 0
        ]

        def score(device: dict) -> int:
            host = manager.get_host_api_info_by_index(int(device["hostApi"]))
            return 100 if int(host["type"]) == pyaudio.paWASAPI else 0

        if configured_name:
            matches = AudioCaptureManager._name_matches(devices, configured_name)
            if matches:
                return max(matches, key=score)
        try:
            return dict(manager.get_default_wasapi_device(d_out=True))
        except OSError:
            return max(devices, key=score) if devices else None

    @staticmethod
    def _find_loopback(manager, speaker: dict):
        try:
            return dict(manager.get_wasapi_loopback_analogue_by_dict(speaker))
        except (LookupError, OSError):
            pass
        loopbacks = [
            dict(device)
            for device in manager.get_loopback_device_info_generator()
        ]
        return AudioCaptureManager._name_match(loopbacks, str(speaker["name"])) or (
            loopbacks[0] if loopbacks else None
        )

    @staticmethod
    def _name_match(devices, requested: str):
        matches = AudioCaptureManager._name_matches(devices, requested)
        return matches[0] if matches else None

    @staticmethod
    def _name_matches(devices, requested: str) -> list[dict]:
        needle = requested.casefold()
        exact = [
            device
            for device in devices
            if str(device["name"]).casefold() == needle
        ]
        if exact:
            return exact
        return [
            device
            for device in devices
            if needle in str(device["name"]).casefold()
            or str(device["name"]).casefold() in needle
        ]
