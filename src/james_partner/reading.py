from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher


def _words(text: str) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.findall(r"[a-z0-9]+", normalized)


@dataclass(slots=True)
class ReadingTracker:
    silence_seconds: float = 5.0
    completion_grace_seconds: float = 1.0
    active: bool = False
    answer_words: list[str] | None = None
    spoken_words: list[str] | None = None
    shown_at: float = 0.0
    last_speech_at: float = 0.0
    progress: float = 0.0

    def show(self, answer: str, *, now: float | None = None) -> None:
        instant = time.monotonic() if now is None else now
        self.answer_words = _words(answer)
        self.spoken_words = []
        self.shown_at = instant
        self.last_speech_at = instant
        self.progress = 0.0
        self.active = bool(self.answer_words)

    def clear(self) -> None:
        self.active = False
        self.answer_words = []
        self.spoken_words = []
        self.progress = 0.0

    def observe_speech(self, transcript: str, *, now: float | None = None) -> float:
        if not self.active or not self.answer_words:
            return self.progress
        words = _words(transcript)
        if not words:
            return self.progress
        instant = time.monotonic() if now is None else now
        self.last_speech_at = instant
        assert self.spoken_words is not None
        self.spoken_words.extend(words)
        max_history = max(len(self.answer_words) * 2, 80)
        self.spoken_words = self.spoken_words[-max_history:]

        answer_text = " ".join(self.answer_words)
        spoken_text = " ".join(self.spoken_words)
        fuzzy = SequenceMatcher(None, answer_text, spoken_text, autojunk=False).ratio()
        overlap = len(set(self.answer_words) & set(self.spoken_words)) / max(
            1, len(set(self.answer_words))
        )
        length_coverage = min(1.0, len(self.spoken_words) / len(self.answer_words))
        self.progress = min(1.0, max(self.progress, fuzzy, overlap * length_coverage))
        return self.progress

    def should_hide(self, *, now: float | None = None) -> bool:
        if not self.active:
            return False
        instant = time.monotonic() if now is None else now
        quiet_for = instant - self.last_speech_at
        if self.progress >= 0.85 and quiet_for >= self.completion_grace_seconds:
            return True
        return quiet_for >= self.silence_seconds
