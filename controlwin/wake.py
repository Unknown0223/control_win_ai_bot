"""Ism bilan uyg'otish: mikrofon mahalliy. Uxlaganda faqat chaqirish ismi ishni ochadi."""
from __future__ import annotations

import threading

from .audio import AudioError, Microphone, Utterances, to_wav
from .speech_local import command_after_wake, heard_sleep, heard_wake, recognizer_ready, speak, transcribe_wav
from .voice_id import owner_speaking


def should_listen_wake(*, wake_listen: bool, asleep: bool, hidden: bool,
                       session_alive: bool, mic_on: bool, working: bool,
                       speaking: bool = False) -> bool:
    """Ish ketayotganda uyg'otish tinglovi o'chadi: AI javobi qayta buyruq bo'lib ketmasin."""
    if hidden:
        return False
    if speaking:
        return False
    if session_alive and (mic_on or working):
        return False
    return bool(wake_listen or asleep)


class WakeListen:
    def __init__(self, settings, on_heard, on_command, is_asleep=None, on_wake=None):
        self.settings = settings
        self.on_heard = on_heard
        self.on_command = on_command
        self.is_asleep = is_asleep or (lambda: False)
        self.on_wake = on_wake or (lambda: None)
        self._mic = Microphone(self._chunk)
        self._utt = Utterances(self._utterance)
        self._armed = False
        self._lock = threading.Lock()

    @property
    def active(self) -> bool:
        return self._mic.active

    def start(self) -> None:
        asleep = self.is_asleep()
        if (not self.settings.wake_listen and not asleep) or self._mic.active:
            return
        try:
            self._utt.reset()
            self._mic.start()
        except AudioError:
            self.on_heard("Mikrofon ochilmadi. Sozlamalar, Ovoz, «Mikrofon ruxsati».")

    def stop(self) -> None:
        self._armed = False
        self._mic.stop()

    def _chunk(self, chunk: bytes) -> None:
        self._utt.feed(chunk)

    def _utterance(self, pcm: bytes) -> None:
        threading.Thread(target=self._handle, args=(pcm,), daemon=True, name="uygon").start()

    def _handle(self, pcm: bytes) -> None:
        wav = to_wav(pcm)
        text = transcribe_wav(wav) or backup_transcribe(self.settings, wav)
        name = (self.settings.wake_name or "Yordamchi").strip() or "Yordamchi"
        if not text:
            if self.is_asleep():
                self.on_heard(f"Uxlayapman. Davom etish uchun \"{name}\" deb chaqiring.")
            elif not recognizer_ready():
                self.on_heard("Windows nutqni tanimaydi. Sozlamalar, Ovoz: mikrofon va nutq yo'riqnomasi.")
            else:
                self.on_heard("Gap eshitildi, lekin matnga aylanmadi. Mikrofon ruxsatini tekshiring.")
            return
        if not owner_speaking(self.settings, pcm):
            self.on_heard("Bu ovoz egasiniki emas. Buyruq bajarilmadi.")
            return
        with self._lock:
            armed, self._armed = self._armed, False
        if self.is_asleep():
            if not heard_wake(text, name):
                self.on_heard(f"Uxlayapman. Davom etish uchun \"{name}\" deb chaqiring.")
                return
            self.on_wake()
            rest = command_after_wake(text, name)
            speak("Eshitaman")
            if rest and not heard_sleep(rest):
                self.on_heard("Eshitaman. " + rest)
                self.on_command(rest)
                return
            with self._lock:
                self._armed = True
            self.on_heard("Eshitaman. Buyruq bering.")
            return
        if armed:
            command = command_after_wake(text, name) or text
            self.on_heard(command)
            self.on_command(command)
            return
        if heard_sleep(text):
            self.on_command(text)
            return
        if not heard_wake(text, name):
            self.on_heard(text)
            self.on_command(text)
            return
        rest = command_after_wake(text, name)
        speak("Eshitaman")
        self.on_heard("Eshitaman. " + (rest or "Buyruq bering."))
        if rest:
            self.on_command(rest)
            return
        with self._lock:
            self._armed = True


def backup_transcribe(settings, wav: bytes) -> str:
    """Windows tanigichi bo'lmasa, kalit borida AI zaxirasi. Kalit matnga chiqmaydi."""
    ready = getattr(settings, "ready", None)
    if not callable(ready) or not ready():
        return ""
    import asyncio
    import httpx
    from .providers import transcribe

    async def go() -> str:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10)) as client:
            return await transcribe(settings, wav, client)

    try:
        return (asyncio.run(go()) or "").strip()
    except Exception:
        return ""
