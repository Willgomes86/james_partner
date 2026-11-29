from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import RLock


@dataclass(frozen=True, slots=True)
class TranscriptEntry:
    created_at: datetime
    text: str


class RollingContext:
    def __init__(self, minutes: int = 45, max_characters: int = 24_000) -> None:
        self._window = timedelta(minutes=minutes)
        self._max_characters = max_characters
        self._entries: deque[TranscriptEntry] = deque()
        self._lock = RLock()

    def add(self, text: str, created_at: datetime | None = None) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        now = created_at or datetime.now()
        with self._lock:
            self._entries.append(TranscriptEntry(now, cleaned))
            self._trim(now)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def render(self, now: datetime | None = None) -> str:
        current = now or datetime.now()
        with self._lock:
            self._trim(current)
            return "\n".join(
                f"[{entry.created_at:%H:%M:%S}] {entry.text}"
                for entry in self._entries
            )

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def _trim(self, now: datetime) -> None:
        cutoff = now - self._window
        while self._entries and self._entries[0].created_at < cutoff:
            self._entries.popleft()

        current_size = sum(len(entry.text) for entry in self._entries)
        while self._entries and current_size > self._max_characters:
            current_size -= len(self._entries.popleft().text)

