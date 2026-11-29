from __future__ import annotations

import base64
import json
import threading
from collections.abc import Callable
from urllib.parse import quote

import websocket

from james_partner.config import Settings


def create_transcriber(settings: Settings, **callbacks):
    if settings.uses_local:
        from james_partner.local_transcription import LocalWhisperTranscriber

        return LocalWhisperTranscriber(settings, **callbacks)
    return RealtimeTranscriber(settings, **callbacks)


class RealtimeTranscriber:
    def __init__(
        self,
        settings: Settings,
        *,
        on_partial: Callable[[str], None],
        on_transcript: Callable[[str], None],
        on_status: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self._settings = settings
        self._on_partial = on_partial
        self._on_transcript = on_transcript
        self._on_status = on_status
        self._on_error = on_error
        self._stop = threading.Event()
        self._connected = threading.Event()
        self._fatal_error = threading.Event()
        self._thread: threading.Thread | None = None
        self._ws: websocket.WebSocketApp | None = None
        self._send_lock = threading.Lock()
        self._partial_by_item: dict[str, str] = {}

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._fatal_error.clear()
        self._thread = threading.Thread(
            target=self._connection_loop,
            name="james-transcription",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._connected.clear()
        ws = self._ws
        if ws:
            ws.close()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=3.0)
        self._thread = None
        self._ws = None

    def send_audio(self, pcm16: bytes) -> None:
        if not pcm16 or not self._connected.is_set():
            return
        self._send_json(
            {
                "type": "input_audio_buffer.append",
                "audio": base64.b64encode(pcm16).decode("ascii"),
            }
        )

    def _connection_loop(self) -> None:
        backoff_seconds = 1.0
        while not self._stop.is_set() and not self._fatal_error.is_set():
            model = quote(self._settings.realtime_model, safe="")
            url = f"wss://api.openai.com/v1/realtime?model={model}"
            headers = [f"Authorization: Bearer {self._settings.api_key}"]
            self._ws = websocket.WebSocketApp(
                url,
                header=headers,
                on_open=self._handle_open,
                on_message=self._handle_message,
                on_error=self._handle_error,
                on_close=self._handle_close,
            )
            self._on_status("Conectando à transcrição em tempo real...")
            self._ws.run_forever(ping_interval=20, ping_timeout=10)
            self._connected.clear()
            if self._fatal_error.is_set():
                break
            if self._stop.wait(backoff_seconds):
                break
            backoff_seconds = min(backoff_seconds * 2.0, 15.0)

    def _handle_open(self, _ws) -> None:
        self._partial_by_item.clear()
        self._send_json(self.session_update_event())

    def _handle_message(self, _ws, message: str) -> None:
        try:
            event = json.loads(message)
        except json.JSONDecodeError:
            self._on_error("A transcrição retornou uma mensagem inválida.")
            return

        event_type = event.get("type", "")
        if event_type in {"session.created", "session.updated"}:
            if event_type == "session.updated":
                self._connected.set()
                self._on_status("James está ouvindo. Diga “James” para ativar.")
            return

        if event_type == "conversation.item.input_audio_transcription.delta":
            item_id = str(event.get("item_id", "current"))
            delta = str(event.get("delta", ""))
            self._partial_by_item[item_id] = self._partial_by_item.get(item_id, "") + delta
            self._on_partial(self._partial_by_item[item_id])
            return

        if event_type == "conversation.item.input_audio_transcription.completed":
            item_id = str(event.get("item_id", "current"))
            transcript = str(event.get("transcript", "")).strip()
            self._partial_by_item.pop(item_id, None)
            self._on_partial("")
            if transcript:
                self._on_transcript(transcript)
            return

        if event_type == "error":
            error = event.get("error", {})
            message_text = error.get("message", "Erro desconhecido na API Realtime")
            code = str(error.get("code", ""))
            error_type = str(error.get("type", ""))
            friendly, fatal = _friendly_api_error(
                str(message_text), code=code, error_type=error_type
            )
            if fatal:
                self._fatal_error.set()
            self._on_error(friendly)
            if fatal and self._ws:
                self._ws.close()

    def _handle_error(self, _ws, error) -> None:
        self._connected.clear()
        if self._stop.is_set() or self._fatal_error.is_set():
            return
        friendly, fatal = _friendly_api_error(str(error))
        if fatal:
            self._fatal_error.set()
        self._on_error(friendly)

    def _handle_close(self, _ws, _status_code, _message) -> None:
        self._connected.clear()
        if not self._stop.is_set() and not self._fatal_error.is_set():
            self._on_status("Transcrição desconectada; tentando reconectar...")

    def _send_json(self, event: dict[str, object]) -> None:
        ws = self._ws
        if ws is None:
            return
        try:
            with self._send_lock:
                ws.send(json.dumps(event, ensure_ascii=False))
        except (websocket.WebSocketException, OSError) as exc:
            if not self._stop.is_set():
                self._on_error(f"Não foi possível enviar áudio: {exc}")

    def session_update_event(self) -> dict[str, object]:
        return {
            "type": "session.update",
            "session": {
                "type": "transcription",
                "audio": {
                    "input": {
                        "format": {
                            "type": "audio/pcm",
                            "rate": self._settings.sample_rate,
                        },
                        "transcription": {
                            "model": self._settings.transcription_model,
                            "prompt": (
                                "Conversa em português do Brasil com um assistente "
                                f"chamado {self._settings.wake_word}."
                            ),
                            "keywords": [
                                self._settings.wake_word,
                                "modo reunião",
                                "encerrar reunião",
                            ],
                            "languages": [self._settings.language],
                            "delay": "low",
                        },
                        "turn_detection": {
                            "type": "server_vad",
                            "threshold": 0.5,
                            "prefix_padding_ms": 300,
                            "silence_duration_ms": 650,
                        },
                    }
                },
            },
        }


def _friendly_api_error(
    message: str, *, code: str = "", error_type: str = ""
) -> tuple[str, bool]:
    marker = f"{code} {error_type} {message}".casefold()
    if "insufficient_quota" in marker or "current quota" in marker:
        return (
            "A API OpenAI recusou a conexão por falta de saldo/quota. "
            "Ative o faturamento ou adicione créditos em "
            "platform.openai.com/settings/organization/billing/overview e, "
            "depois, pare e inicie o James novamente.",
            True,
        )
    if any(
        token in marker
        for token in ("invalid_api_key", "authentication_error", "status 401", "401 unauthorized")
    ):
        return (
            "A API OpenAI recusou a chave. Gere uma nova chave no mesmo projeto "
            "que possui faturamento e salve-a novamente no James.",
            True,
        )
    if "model_not_found" in marker or "does not have access to model" in marker:
        return (
            "A conta da API não possui acesso ao modelo de transcrição configurado.",
            True,
        )
    return f"Conexão de transcrição: {message}", False
