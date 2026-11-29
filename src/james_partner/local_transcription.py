from __future__ import annotations

import math
import queue
import re
import subprocess
import threading
import uuid
import wave
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np

from james_partner.config import Settings


_TECHNICAL_PROMPT = (
    "Conversa em português do Brasil sobre desenvolvimento de software e entrevista "
    "técnica. James, Python, Django, Django REST Framework, DRF, API REST, JavaScript, "
    "Celery, Redis, PostgreSQL, GitHub, AWS, GCP, OpenCV, OAuth, serializer, viewset, "
    "middleware, QuerySet, worker, broker, cache, RBAC, JWT, OAuth, Docker, Kubernetes, "
    "pytest, índice, EXPLAIN ANALYZE, consulta lenta, mapeamento de microsserviço e deploy."
)


class LocalWhisperTranscriber:
    """Segments PCM with local VAD and transcribes each utterance with whisper.cpp."""

    def __init__(
        self,
        settings: Settings,
        *,
        on_partial: Callable[[str], None],
        on_transcript: Callable[[str], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.settings = settings
        self.on_partial = on_partial
        self.on_transcript = on_transcript
        self.on_status = on_status
        self.on_error = on_error
        self._connected = threading.Event()
        self._stop = threading.Event()
        self._meeting_mode = False
        self._lock = threading.RLock()
        self._utterances: queue.Queue[bytes | None] = queue.Queue(maxsize=4)
        self._worker: threading.Thread | None = None
        self._pre_roll: deque[bytes] = deque(maxlen=3)
        self._speech: list[bytes] = []
        self._speech_ms = 0
        self._silence_ms = 0
        self._chunk_ms = max(
            1, round(settings.chunk_frames / settings.sample_rate * 1000)
        )
        self._cache_dir = settings.data_dir / "cache" / "local_audio"

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def start(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        if not self.settings.local_whisper_executable.exists():
            raise RuntimeError("Whisper local ausente. Execute setup.bat novamente.")
        if not self.settings.local_whisper_model.exists():
            raise RuntimeError("Modelo de transcrição local ausente. Execute setup.bat novamente.")
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_cache()
        self._stop.clear()
        self._connected.set()
        self._worker = threading.Thread(
            target=self._worker_loop,
            name="james-whisper-local",
            daemon=True,
        )
        self._worker.start()
        self.on_status("Transcrição local pronta. O áudio não será enviado à internet.")

    def stop(self) -> None:
        self._connected.clear()
        self._stop.set()
        with self._lock:
            self._finish_utterance()
        try:
            self._utterances.put_nowait(None)
        except queue.Full:
            pass
        if self._worker and self._worker is not threading.current_thread():
            self._worker.join(timeout=4.0)
        self._worker = None

    def send_audio(self, pcm16: bytes) -> None:
        if not pcm16 or not self._connected.is_set():
            return
        level = _pcm_level_db(pcm16)
        speaking = level >= self.settings.local_vad_db
        with self._lock:
            if not self._speech:
                self._pre_roll.append(pcm16)
                if not speaking:
                    return
                self._speech.extend(self._pre_roll)
                self._pre_roll.clear()
                self._speech_ms = self._chunk_ms
                self._silence_ms = 0
                self.on_partial("Ouvindo fala local...")
                return

            self._speech.append(pcm16)
            if speaking:
                self._speech_ms += self._chunk_ms
                self._silence_ms = 0
            else:
                self._silence_ms += self._chunk_ms
            total_seconds = len(self._speech) * self._chunk_ms / 1000
            if (
                self._silence_ms >= self.settings.local_silence_ms
                or total_seconds >= self.settings.local_max_utterance_seconds
            ):
                self._finish_utterance()

    def set_meeting_mode(self, enabled: bool) -> None:
        with self._lock:
            self._meeting_mode = enabled

    def _finish_utterance(self) -> None:
        if not self._speech:
            return
        audio = b"".join(self._speech)
        speech_ms = self._speech_ms
        self._speech = []
        self._speech_ms = 0
        self._silence_ms = 0
        self._pre_roll.clear()
        self.on_partial("")
        if speech_ms < 350:
            return
        try:
            self._utterances.put_nowait(audio)
        except queue.Full:
            self.on_error(
                "A transcrição local está atrasada; um trecho de fala foi descartado."
            )

    def _worker_loop(self) -> None:
        while not self._stop.is_set() or not self._utterances.empty():
            try:
                audio = self._utterances.get(timeout=0.25)
            except queue.Empty:
                continue
            if audio is None:
                break
            try:
                transcript = self._transcribe(audio)
                if transcript:
                    self.on_transcript(transcript)
            except Exception as exc:
                if not self._stop.is_set():
                    self.on_error(f"Transcrição local: {exc}")

    def _transcribe(self, pcm16: bytes) -> str:
        identifier = uuid.uuid4().hex
        wave_path = self._cache_dir / f"{identifier}.wav"
        output_prefix = self._cache_dir / identifier
        output_path = output_prefix.with_suffix(".txt")
        try:
            _write_resampled_wave(
                wave_path,
                pcm16,
                source_rate=self.settings.sample_rate,
                target_rate=16_000,
            )
            with self._lock:
                meeting_mode = self._meeting_mode
            fast_model = self.settings.local_whisper_fast_model
            utterance_seconds = len(pcm16) / (self.settings.sample_rate * 2)
            # Short questions need low latency. Longer meeting turns benefit more
            # from the base model because they carry decisions and context.
            use_precise_model = meeting_mode and utterance_seconds >= 8.0
            model = (
                self.settings.local_whisper_model
                if use_precise_model or not fast_model.exists()
                else fast_model
            )
            command = [
                str(self.settings.local_whisper_executable),
                "-m",
                str(model),
                "-f",
                str(wave_path),
                "-l",
                self.settings.language,
                "-t",
                str(self.settings.local_whisper_threads),
                "-ac",
                "768",
                "--prompt",
                _TECHNICAL_PROMPT,
                "-nt",
                "-np",
                "-otxt",
                "-of",
                str(output_prefix),
            ]
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()[-500:]
                raise RuntimeError(detail or f"whisper.cpp retornou {result.returncode}")
            text = output_path.read_text(encoding="utf-8", errors="replace") if output_path.exists() else result.stdout
            return _clean_transcript(text)
        finally:
            for path in (wave_path, output_path):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _cleanup_cache(self) -> None:
        resolved = self._cache_dir.resolve()
        if resolved.name != "local_audio":
            return
        for pattern in ("*.wav", "*.txt"):
            for path in resolved.glob(pattern):
                try:
                    path.unlink()
                except OSError:
                    pass


def _pcm_level_db(raw: bytes) -> float:
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if samples.size == 0:
        return -80.0
    rms = float(np.sqrt(np.mean(np.square(samples), dtype=np.float64)))
    return -80.0 if rms <= 1e-8 else max(-80.0, 20 * math.log10(rms))


def _write_resampled_wave(
    path: Path, raw: bytes, *, source_rate: int, target_rate: int
) -> None:
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if samples.size:
        # Headset microphones are commonly much quieter than webcam microphones.
        # Remove DC and apply a bounded gain so Whisper receives consistent speech
        # without aggressively amplifying room noise or clipping loud syllables.
        samples -= float(np.mean(samples, dtype=np.float64))
        rms = float(np.sqrt(np.mean(np.square(samples), dtype=np.float64)))
        peak = float(np.max(np.abs(samples)))
        if rms >= 64.0 and peak > 0.0:
            gain = min(4.0, 4_500.0 / rms, 30_000.0 / peak)
            samples *= max(0.5, gain)
    if source_rate != target_rate and samples.size > 1:
        target_size = max(1, round(samples.size * target_rate / source_rate))
        source_points = np.arange(samples.size, dtype=np.float64)
        target_points = np.linspace(0, samples.size - 1, target_size)
        samples = np.interp(target_points, source_points, samples)
    pcm = np.clip(samples, -32768, 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(target_rate)
        output.writeframes(pcm)


def _clean_transcript(text: str) -> str:
    cleaned = re.sub(r"\[[^]]+]|\([^)]*música[^)]*\)", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _correct_recurring_transcription_errors(cleaned)
    if cleaned.casefold() in {"obrigado", "obrigada", "legendas pela comunidade amara.org"}:
        return ""
    return cleaned


def _correct_recurring_transcription_errors(text: str) -> str:
    """Repairs stable phonetic mistakes observed with the local pt-BR model."""
    corrected = text
    replacements = (
        (r"\b(?:heds|heads|reds|mrds|m\s*r\s*d\s*s)\b", "Redis"),
        (r"\bceleri\b", "Celery"),
        (r"\bribac\b", "RBAC"),
        (r"\bpostgresql\b", "PostgreSQL"),
        (r"\bjava\s+script\b", "JavaScript"),
        (r"\bpostgre(?:s)?\s+sql\b", "PostgreSQL"),
        (r"\bopen\s+cv\b", "OpenCV"),
        (r"\bgit\s+hub\b", "GitHub"),
        (r"\bdjan(?:go|gou)\b|\bjango\b", "Django"),
    )
    for pattern, replacement in replacements:
        corrected = re.sub(pattern, replacement, corrected, flags=re.IGNORECASE)
    corrected = re.sub(
        r"\bgame\s+screen\s+soyu\b",
        "quem sou eu?",
        corrected,
        flags=re.IGNORECASE,
    )
    duplicate = re.fullmatch(
        r"(James\s*,?\s*)(.+?)[.!?]+\s*James\s*,?\s*(.+?)[.!?]*",
        corrected,
        flags=re.IGNORECASE,
    )
    if duplicate:
        first = re.sub(r"\s+", " ", duplicate.group(2)).strip(" ,.!?").casefold()
        second = re.sub(r"\s+", " ", duplicate.group(3)).strip(" ,.!?").casefold()
        if first == second:
            corrected = f"James, {duplicate.group(2).strip(' ,.!?')}."
    corrected = re.sub(
        r"^com\s+você\s+(?=analisa\b)",
        "Como você ",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"\buma\s+lente\s+(?:dona|dão)(?:\s+na)?\s+consulta\b",
        "uma lentidão na consulta",
        corrected,
        flags=re.IGNORECASE,
    )
    topic_fragment = re.fullmatch(
        r"(?:(James)\s*,?\s*)?(?:ok|okay)\s*,?\s*(?:[eé]\s+)?"
        r"(RBAC|PostgreSQL|Redis|Celery|Django|Python|JavaScript|Docker|"
        r"Kubernetes|FastAPI|TypeScript|React|Node(?:\.js)?|JWT|OAuth)\s*[.!?]*",
        corrected,
        flags=re.IGNORECASE,
    )
    if topic_fragment:
        wake = "James, " if topic_fragment.group(1) else ""
        topic = topic_fragment.group(2)
        canonical = {
            "rbac": "RBAC",
            "postgresql": "PostgreSQL",
            "javascript": "JavaScript",
            "fastapi": "FastAPI",
            "typescript": "TypeScript",
            "node": "Node.js",
            "node.js": "Node.js",
            "jwt": "JWT",
            "oauth": "OAuth",
        }.get(topic.casefold(), topic)
        corrected = f"{wake}o que é {canonical}?"
    corrected = re.sub(r"\bo\s+la\s+(?=James\b)", "Olá ", corrected, flags=re.IGNORECASE)
    corrected = re.sub(r"\bpsoeu\b", "quem sou eu?", corrected, flags=re.IGNORECASE)
    corrected = re.sub(
        r"\bJames\s*,?\s*quem sou eu\?\s*[.!?]*\s*"
        r"James\s*,?\s*quem sou eu\?\s*[.!?]*",
        "James, quem sou eu?",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"^(?:seixe|seite|sete)\s+(?=(?:para\s+mim\s+)?um\s+exemplo\b)",
        "Cite ",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"\bvocê\s+o\s+utilizou\s+(Celery|Redis)\b",
        r"você utilizou \1",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"\b(?:apliamento|apleamento)\s+de\s+(?:um\s+)?"
        r"micro[\s-]*(?:serivistas?|servistas?|servi[cç]os?)\b",
        "mapeamento de um microsserviço",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"\b(?:quen[cç]ou|quem\s*sou)\s+eu\b[.!?]*",
        "quem sou eu?",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"\bkhe\s+Redis\b[.!?]*",
        "o que é Redis?",
        corrected,
        flags=re.IGNORECASE,
    )
    corrected = re.sub(
        r"^onde\s+você\s+utilizo(?:u)?\s+o?\s*(.+?)[.!?]*$",
        r"Onde você utilizou \1?",
        corrected,
        flags=re.IGNORECASE,
    )
    project_mishear = re.fullmatch(
        r"com\s+o\s+projeto\s+pessoal\s*,?\s*você\s+chegou\s+a\s+"
        r"utilizar\s+(.+?)[.!?]*",
        corrected,
        flags=re.IGNORECASE,
    )
    if project_mishear:
        technology = project_mishear.group(1).strip()
        return f"Em qual projeto pessoal você chegou a utilizar {technology}?"
    moment_mishear = re.fullmatch(
        r"(?:com\s+momento|enquanto)\s*,?\s*você\s+optou\s+(?:por|em)\s+"
        r"utilizar\s+(.+?)[.!?]*",
        corrected,
        flags=re.IGNORECASE,
    )
    if moment_mishear:
        technology = moment_mishear.group(1).strip()
        return f"Em qual momento você optou por utilizar {technology}?"
    corrected = re.sub(
        r"\b(?:o\s+)?modelos?\s+da\s+cincronos?\b",
        "modelos assíncronos",
        corrected,
        flags=re.IGNORECASE,
    )
    if re.fullmatch(
        r"defin(?:o|a|am)\s+(?:mapei|uma\s*pei|mapai)[.!?]*",
        corrected,
        flags=re.IGNORECASE,
    ):
        return "Defina uma API."
    return corrected
