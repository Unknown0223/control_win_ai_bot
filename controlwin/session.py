"""Seans: dvigatelni alohida oqimda yuritadi va UI bilan bog'laydi."""
from __future__ import annotations

import asyncio
import threading
import traceback

from .audio import AudioError, Microphone, Speaker, Utterances, loudness
from .config import Settings, data_dir
from .control import Controller, Stopped
from .engine_live import LiveEngine
from .engine_step import StepEngine
from .providers import ProviderError
from .screen import Screen
from .tools import Executor, Hooks
from .voice_id import OwnerGate, owner_speaking


class Events:
    """UI shu metodlarni almashtiradi. Hammasi boshqa oqimdan chaqiriladi."""
    def state(self, name: str) -> None: ...
    def status(self, text: str) -> None: ...
    def message(self, text: str, partial: bool = False) -> None: ...
    def heard(self, text: str) -> None: ...
    def error(self, text: str) -> None: ...
    def usage(self, tokens: int) -> None: ...
    def mic(self, on: bool) -> None: ...
    def closed(self) -> None: ...


class Session:
    def __init__(self, settings: Settings, events: Events, hooks: Hooks, screen: Screen | None = None):
        self.settings = settings
        self.events = events
        self.controller = Controller(settings.speed)
        self.executor = Executor(settings, hooks, screen or Screen(), self.controller)
        self.mic_on = False
        self.mic_level = 0.0
        self.speaker: Speaker | None = None     # jonli dvigatel qo'yadi
        self.paused = False
        self.loop: asyncio.AbstractEventLoop | None = None
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.mic_chunks: asyncio.Queue = asyncio.Queue()
        self._resume = asyncio.Event()
        self._main: asyncio.Task | None = None
        self._ready = threading.Event()
        self._live = False
        self._microphone = Microphone(self._on_audio)
        self._gate = OwnerGate(settings)
        self._utterances = Utterances(self._heard_utterance)
        self._thread = threading.Thread(target=self._thread_main, name="seans", daemon=True)
        for name in ("state", "status", "message", "heard", "error", "usage"):
            setattr(self, name, getattr(events, name))

    # --- UI oqimidan chaqiriladi ----------------------------------------------------
    def start(self) -> None:
        self._thread.start()
        self._ready.wait(5)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def send_text(self, text: str) -> None:
        self._call(self._new_text, text)

    def set_mic(self, on: bool) -> None:
        self._call(self._set_mic, on)

    def resume(self) -> None:
        self._call(self._do_resume)

    def voice_levels(self) -> tuple[float, float]:
        """(mikrofon, AI ovozi) balandligi 0..1: avatar harakati uchun."""
        return self.mic_level if self.mic_on else 0.0, self.speaker.level if self.speaker else 0.0

    def human_typing(self) -> None:
        """Foydalanuvchi boshqa ilovada yozyapti: agent joy beradi."""
        self.controller.human_input()

    def stop(self) -> None:
        self.controller.stop.set()
        self._call(lambda: self._main and self._main.cancel())

    def join(self, timeout: float = 5) -> None:
        self._thread.join(timeout)

    def _call(self, function, *args) -> None:
        if self.loop and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(function, *args)
            except RuntimeError:
                pass        # seans shu lahzada yopildi

    # --- seans oqimida -----------------------------------------------------------------
    def _new_text(self, text: str) -> None:
        self.inbox.put_nowait(("text", text))
        self._do_resume()

    def _do_resume(self) -> None:
        self._resume.set()

    def _set_mic(self, on: bool) -> None:
        if on == self.mic_on:
            return
        if on:
            try:
                self._microphone.start()
            except AudioError as error:
                self.error(str(error))
                self.events.mic(False)
                return
            self._utterances.reset()
            self._gate.reset()
        else:
            self._microphone.stop()
            self.mic_chunks.put_nowait(None)
        self.mic_on = on
        self.events.mic(on)

    def _on_audio(self, chunk: bytes) -> None:
        self.mic_level = loudness(chunk)
        self._call(self._route_audio, chunk)

    def _heard_utterance(self, pcm: bytes) -> None:
        if owner_speaking(self.settings, pcm):
            self.inbox.put_nowait(("audio", pcm))

    def _route_audio(self, chunk: bytes) -> None:
        chunk = self._gate.feed(chunk)
        if self._live:
            if self.mic_chunks.qsize() > 50:        # ulanish kutilyapti: eski ovoz to'planib qolmasin
                self.mic_chunks.get_nowait()
            self.mic_chunks.put_nowait(chunk)
        else:
            self._utterances.feed(chunk)

    def take_texts(self) -> list[str]:
        texts, rest = [], []
        while not self.inbox.empty():
            item = self.inbox.get_nowait()
            (texts.append(item[1]) if item[0] == "text" else rest.append(item))
        for item in rest:
            self.inbox.put_nowait(item)
        return texts

    async def wait_for_user(self) -> None:
        self.paused = True
        if self.inbox.empty():
            self._resume.clear()
        self.state("paused")
        try:
            await self._resume.wait()
        finally:
            self.paused = False
            self.controller.begin()
        self.state("working")

    async def _run(self) -> None:
        self._main = asyncio.current_task()
        self._ready.set()
        preset = self.settings.preset()
        if preset["engine"] == "live":
            self._live = True
            live = LiveEngine(self, preset)
            try:
                await live.run()
                return
            except ProviderError as error:
                if not (self.settings.fallback and error.kind != "auth"):
                    raise
                self._live = False
                self.error(f"Jonli rejim hozir mavjud emas, zaxira rejimga o'tdim. {error}")
                if live.unfinished and live.last_request:
                    self.inbox.put_nowait(("text", f"{live.last_request}\n\n(Part of this may already be done. "
                                                   "Check the screen first and do not repeat finished steps.)"))
            preset = self.settings.preset("gemini_lite")
        await StepEngine(self, preset).run()

    def _thread_main(self) -> None:
        self.loop = asyncio.new_event_loop()
        try:
            self.loop.run_until_complete(self._run())
        except (asyncio.CancelledError, Stopped):
            pass
        except ProviderError as error:
            self.error(str(error))
        except Exception as error:      # kutilmagan xato: seans yopiladi, tafsilot faylga yoziladi
            (data_dir() / "xato.log").write_text(traceback.format_exc(), "utf-8")
            self.error(f"Kutilmagan xato: {type(error).__name__}: {error}")
        finally:
            self._ready.set()
            self._microphone.stop()
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.run_until_complete(self.loop.shutdown_default_executor())
            self.loop.close()
            self.events.closed()
