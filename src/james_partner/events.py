from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class JamesMode(StrEnum):
    STOPPED = "stopped"
    STANDBY = "standby"
    ARMED = "armed"
    MEETING = "meeting"


class AnswerMode(StrEnum):
    VISUAL = "visual"
    PRIVATE_AUDIO = "private_audio"


class EventKind(StrEnum):
    STATUS = "status"
    MODE = "mode"
    PARTIAL_TRANSCRIPT = "partial_transcript"
    TRANSCRIPT = "transcript"
    ANSWER_STARTED = "answer_started"
    ANSWER = "answer"
    ANSWER_CLEAR = "answer_clear"
    READING_PROGRESS = "reading_progress"
    OUTPUT_MODE = "output_mode"
    SPEECH_STARTED = "speech_started"
    SPEECH_FINISHED = "speech_finished"
    PROFILE_UPDATED = "profile_updated"
    IDENTITY = "identity"
    SECURITY_ALERT = "security_alert"
    LEVEL = "level"
    ERROR = "error"
    DEVICES = "devices"


@dataclass(frozen=True, slots=True)
class JamesEvent:
    kind: EventKind
    text: str = ""
    payload: dict[str, object] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
