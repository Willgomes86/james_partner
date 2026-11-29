from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


def _optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


@dataclass(frozen=True, slots=True)
class Settings:
    api_key: str = ""
    provider: str = "local"
    wake_word: str = "James"
    assistant_model: str = "gpt-5.6"
    realtime_model: str = "gpt-realtime-2.1"
    transcription_model: str = "gpt-live-transcribe"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "cedar"
    language: str = "pt"
    microphone_name: str | None = None
    speaker_name: str | None = None
    private_speaker_name: str | None = None
    camera_index: int = 0
    face_recognition: bool = True
    face_session_seconds: int = 90
    voice_presence_db: float = -42.0
    proactive_answers: bool = True
    context_minutes: int = 45
    activation_timeout_seconds: int = 10
    sample_rate: int = 24_000
    chunk_frames: int = 2_400
    response_mode: str = "visual"
    hide_after_silence_seconds: float = 5.0
    exclude_from_capture: bool = True
    web_salary_search: bool = True
    local_vad_db: float = -40.0
    local_silence_ms: int = 650
    local_max_utterance_seconds: int = 15
    local_whisper_threads: int = 4
    local_llm_port: int = 39281
    local_llm_threads: int = 3
    data_dir: Path = Path(".james_data")

    @classmethod
    def load(cls, project_root: Path | None = None) -> "Settings":
        root = project_root or Path.cwd()
        load_dotenv(root / ".env", override=False)
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            try:
                import keyring

                api_key = (
                    keyring.get_password("James Partner", "openai-api-key") or ""
                ).strip()
            except Exception:
                # Environments without a credential backend can still use .env.
                pass
        return cls(
            api_key=api_key,
            provider=(os.getenv("JAMES_PROVIDER", "local").strip().casefold() or "local"),
            wake_word=os.getenv("JAMES_WAKE_WORD", "James").strip() or "James",
            assistant_model=os.getenv("JAMES_ASSISTANT_MODEL", "gpt-5.6").strip(),
            realtime_model=os.getenv("JAMES_REALTIME_MODEL", "gpt-realtime-2.1").strip(),
            transcription_model=os.getenv(
                "JAMES_TRANSCRIPTION_MODEL", "gpt-live-transcribe"
            ).strip(),
            tts_model=os.getenv("JAMES_TTS_MODEL", "gpt-4o-mini-tts").strip(),
            tts_voice=os.getenv("JAMES_TTS_VOICE", "cedar").strip() or "cedar",
            language=os.getenv("JAMES_LANGUAGE", "pt").strip() or "pt",
            microphone_name=_optional(os.getenv("JAMES_MICROPHONE")),
            speaker_name=_optional(os.getenv("JAMES_SPEAKER")),
            private_speaker_name=_optional(os.getenv("JAMES_PRIVATE_SPEAKER")),
            camera_index=max(0, int(os.getenv("JAMES_CAMERA_INDEX", "0"))),
            face_recognition=_as_bool(os.getenv("JAMES_FACE_RECOGNITION"), True),
            face_session_seconds=max(
                15, int(os.getenv("JAMES_FACE_SESSION_SECONDS", "90"))
            ),
            voice_presence_db=float(os.getenv("JAMES_VOICE_PRESENCE_DB", "-42")),
            proactive_answers=_as_bool(
                os.getenv("JAMES_PROACTIVE_ANSWERS"), True
            ),
            context_minutes=max(
                1, int(os.getenv("JAMES_CONTEXT_MINUTES", "45"))
            ),
            activation_timeout_seconds=max(
                2, int(os.getenv("JAMES_ACTIVATION_TIMEOUT_SECONDS", "10"))
            ),
            response_mode=(
                os.getenv("JAMES_RESPONSE_MODE", "visual").strip().casefold()
                or "visual"
            ),
            hide_after_silence_seconds=max(
                1.0, float(os.getenv("JAMES_HIDE_AFTER_SILENCE_SECONDS", "5"))
            ),
            exclude_from_capture=_as_bool(
                os.getenv("JAMES_EXCLUDE_FROM_CAPTURE"), True
            ),
            web_salary_search=_as_bool(
                os.getenv("JAMES_WEB_SALARY_SEARCH"), True
            ),
            local_vad_db=float(os.getenv("JAMES_LOCAL_VAD_DB", "-40")),
            local_silence_ms=max(
                400, int(os.getenv("JAMES_LOCAL_SILENCE_MS", "650"))
            ),
            local_max_utterance_seconds=max(
                5, int(os.getenv("JAMES_LOCAL_MAX_UTTERANCE_SECONDS", "15"))
            ),
            local_whisper_threads=max(
                1, int(os.getenv("JAMES_LOCAL_WHISPER_THREADS", "4"))
            ),
            local_llm_port=max(
                1024, int(os.getenv("JAMES_LOCAL_LLM_PORT", "39281"))
            ),
            local_llm_threads=max(
                1, int(os.getenv("JAMES_LOCAL_LLM_THREADS", "3"))
            ),
            data_dir=root / ".james_data",
        )

    @property
    def configured(self) -> bool:
        return self.uses_local or (
            self.api_key.startswith("sk-") and len(self.api_key) > 20
        )

    @property
    def uses_local(self) -> bool:
        return self.provider != "openai"

    @property
    def local_whisper_model(self) -> Path:
        return self.data_dir / "models" / "ggml-base-q5_1.bin"

    @property
    def local_whisper_fast_model(self) -> Path:
        return self.data_dir / "models" / "ggml-tiny-q5_1.bin"

    @property
    def local_llm_model(self) -> Path:
        return self.data_dir / "models" / "qwen2.5-0.5b-instruct-q4_k_m.gguf"

    @property
    def local_llama_executable(self) -> Path:
        return self.data_dir / "runtimes" / "llama" / "llama-server.exe"

    @property
    def local_whisper_executable(self) -> Path:
        return self.data_dir / "runtimes" / "whisper" / "whisper-cli.exe"
