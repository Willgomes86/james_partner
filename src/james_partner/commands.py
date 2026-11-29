from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return re.sub(r"\s+", " ", without_accents.casefold()).strip()


class CommandAction(StrEnum):
    NONE = "none"
    ARM = "arm"
    ASK = "ask"
    ENTER_MEETING = "enter_meeting"
    EXIT_MEETING = "exit_meeting"
    SET_AUDIO = "set_audio"
    SET_VISUAL = "set_visual"


@dataclass(frozen=True, slots=True)
class ParsedCommand:
    action: CommandAction
    query: str = ""


class CommandParser:
    def __init__(self, wake_word: str = "James") -> None:
        self.wake_word = wake_word
        aliases = [wake_word]
        if normalize(wake_word) == "james":
            # Frequent phonetic spellings returned by small Portuguese ASR models.
            aliases.extend(("Jeimes", "Jeymes", "Jamis"))
        escaped = "|".join(re.escape(normalize(alias)) for alias in aliases)
        original_escaped = "|".join(re.escape(alias) for alias in aliases)
        self._wake_pattern = re.compile(rf"\b(?:{escaped})\b", re.IGNORECASE)
        self._wake_original_pattern = re.compile(
            rf"\b(?:{original_escaped})\b", re.IGNORECASE
        )

    def parse(self, transcript: str, *, armed: bool = False) -> ParsedCommand:
        normalized = normalize(transcript)
        match = self._wake_pattern.search(normalized)

        if match:
            after_wake = normalized[match.end() :].strip(" ,.!?:;-_")

            if self._is_audio_mode(after_wake):
                return ParsedCommand(CommandAction.SET_AUDIO)
            if self._is_visual_mode(after_wake):
                return ParsedCommand(CommandAction.SET_VISUAL)
            if self._is_exit_meeting(after_wake):
                return ParsedCommand(CommandAction.EXIT_MEETING)
            if self._is_enter_meeting(after_wake):
                return ParsedCommand(CommandAction.ENTER_MEETING)
            if not after_wake:
                return ParsedCommand(CommandAction.ARM)

            original_query = self._query_after_wake(transcript)
            return ParsedCommand(CommandAction.ASK, original_query)

        if armed and normalized:
            if self._is_audio_mode(normalized):
                return ParsedCommand(CommandAction.SET_AUDIO)
            if self._is_visual_mode(normalized):
                return ParsedCommand(CommandAction.SET_VISUAL)
            if self._is_enter_meeting(normalized):
                return ParsedCommand(CommandAction.ENTER_MEETING)
            if self._is_exit_meeting(normalized):
                return ParsedCommand(CommandAction.EXIT_MEETING)
            return ParsedCommand(CommandAction.ASK, transcript.strip())

        return ParsedCommand(CommandAction.NONE)

    def contains_wake_word(self, transcript: str) -> bool:
        return bool(self._wake_pattern.search(normalize(transcript)))

    @staticmethod
    def _is_enter_meeting(text: str) -> bool:
        return bool(
            re.search(
                r"\b(modo|iniciar|entrar|comecar|ativar)\b.*\b(reuniao|meeting)\b",
                text,
            )
            or re.search(r"\b(reuniao|meeting)\b.*\b(modo)\b", text)
        )

    @staticmethod
    def _is_exit_meeting(text: str) -> bool:
        return bool(
            re.search(
                r"\b(encerrar|finalizar|terminar|sair|parar|desativar)\b.*\b(reuniao|meeting)\b",
                text,
            )
            or re.search(r"\bmodo\s+(normal|espera|standby)\b", text)
        )

    @staticmethod
    def _is_audio_mode(text: str) -> bool:
        return bool(
            re.search(
                r"\b(modo|resposta|responder|ativar|usar)\b.*\b(audio|privado|headset|fone)\b",
                text,
            )
            or re.fullmatch(r"(audio|privado|headset|fone)", text)
        )

    @staticmethod
    def _is_visual_mode(text: str) -> bool:
        return bool(
            re.search(
                r"\b(modo|resposta|responder|ativar|usar)\b.*\b(tela|visual|texto)\b",
                text,
            )
            or re.fullmatch(r"(tela|visual|texto)", text)
        )

    def _query_after_wake(self, original: str) -> str:
        match = self._wake_original_pattern.search(original)
        if not match:
            return original.strip()
        return original[match.end() :].lstrip(" ,.!?:;-_").strip()


_QUESTION_STARTERS = re.compile(
    r"^(como|qual|quais|por que|porque|o que|oque|quem|onde|quando|quanto|"
    r"quantos|quantas|sera|seria|podemos|devemos|consegue|conseguimos|pode|"
    r"da para|da pra|tem como|existe|e possivel|voce sabe)\b"
)

_INTERVIEW_REQUESTS = re.compile(
    r"^(defina|define|descreva|descreve|explique|explica|fale sobre|me fale sobre|"
    r"conte sobre|conte para mim|conta para mim|fale para mim|cite|liste|compare|"
    r"de um exemplo|mostre um exemplo|poderia explicar|voce poderia explicar|"
    r"gostaria que voce explicasse|quero que voce explique)\b"
)


def looks_like_question(text: str) -> bool:
    cleaned = normalize(text).strip(" .,!;:")
    if len(cleaned.split()) < 3:
        return False
    return (
        "?" in text
        or bool(_QUESTION_STARTERS.match(cleaned))
        or bool(_INTERVIEW_REQUESTS.match(cleaned))
    )
