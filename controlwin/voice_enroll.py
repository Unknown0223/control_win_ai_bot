"""Ovoz yozish: ilova matn beradi, gap tugaguncha kutadi. AI chaqirilmaydi."""
from __future__ import annotations

import time

from .audio import Utterances, loudness

RATE = 16000
MIN_BYTES = RATE * 4          # kamida 2 soniya ovoz
MAX_SECONDS = 18

_PROMPTS = {
    "uz": (
        "Mening ovozim shu, men buyruq beraman va yordamchi meni taniydi.",
        "Yordamchi faqat mening gapimni tinglaydi, boshqa ovoz aralashmaydi.",
        "Bugun men kompyuterni o'z ovozim bilan boshqaraman, ishni o'zim aytaman.",
    ),
    "ru": (
        "Это мой голос, я отдаю команды, и помощник узнаёт именно меня.",
        "Помощник слушает только мою речь, чужой голос не должен мешать.",
        "Сегодня я управляю компьютером своим голосом и сам говорю задачу.",
    ),
    "en": (
        "This is my voice, I give the commands, and the assistant should know me.",
        "The assistant listens only to my speech and ignores other voices.",
        "Today I control the computer with my own voice and say the task myself.",
    ),
}


def prompts(lang: str) -> tuple[str, ...]:
    return _PROMPTS.get(lang) or _PROMPTS["uz"]


class PhraseCapture:
    """Bitta gap: jimlikdan keyin yoki gap tugaganda to'xtaydi."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._pcm: bytes | None = None
        self._loud = 0
        self._started = time.monotonic()
        self._utt = Utterances(self._done, silence_ms=800)

    def _done(self, pcm: bytes) -> None:
        self._pcm = pcm

    def feed(self, chunk: bytes) -> None:
        if loudness(chunk) > 0.12:
            self._loud += 1
        self._utt.feed(chunk)

    @property
    def progress(self) -> int:
        if self.utterance is not None:
            return 100
        if self._pcm is not None:
            return 100
        return min(90, self._loud * 6)

    @property
    def utterance(self) -> bytes | None:
        if self._pcm and len(self._pcm) >= MIN_BYTES:
            return self._pcm
        return None

    @property
    def too_short(self) -> bool:
        return self._pcm is not None and len(self._pcm) < MIN_BYTES

    @property
    def timed_out(self) -> bool:
        return self._pcm is None and (time.monotonic() - self._started) > MAX_SECONDS
