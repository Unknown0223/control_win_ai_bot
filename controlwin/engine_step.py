"""Bosqichli dvigatel: skrinshot -> AI -> amallar -> skrinshot. Istalgan API bilan ishlaydi."""
from __future__ import annotations

import asyncio

import httpx

from .audio import to_wav
from .config import THINKING
from .engine_live import needs_continue, needs_retry
from .memory import recent_text, remember
from .prompt import system_prompt
from .providers import ProviderError, make_provider, transcribe
from .observe import attach_screenshot
from .tools import SCREEN_ACTIONS


class StepEngine:
    def __init__(self, session, preset: dict, client: httpx.AsyncClient | None = None):
        self.s = session
        self.preset = preset
        self.executor = session.executor
        self.executor.mapper.mode = preset["coords"]
        self.provider = make_provider(preset, system_prompt(session.settings, False, preset["coords"]), client)

    async def run(self) -> None:
        self.s.state("listening")
        try:
            while True:
                text = await self._next_text()
                if not text:
                    continue
                try:
                    await self._task(text)
                except ProviderError as error:
                    self.s.error(str(error))
                self.s.state("listening")
        finally:
            await self.provider.close()

    async def _next_text(self) -> str:
        kind, value = await self.s.inbox.get()
        if kind == "text":
            return value
        self.s.state("working")
        self.s.status("Ovoz matnga aylantirilmoqda")
        try:
            text = await transcribe(self.s.settings, to_wav(value), self.provider.client)
        except (ProviderError, httpx.HTTPError) as error:
            self.s.error(str(error) or "Ovoz yuborilmadi: internetni tekshiring.")
            self.s.state("listening")
            return ""
        if text:
            self.s.heard(text)
        else:
            self.s.state("listening")
        return text

    async def _ask(self):
        """AI javobini kutadi. Shu paytda yangi buyruq kelsa, eski so'rov bekor qilinib qayta so'raladi."""
        while True:
            self.s.status(THINKING)
            ask = asyncio.create_task(self.provider.ask())
            more = asyncio.create_task(self._next_text())
            try:
                await asyncio.wait({ask, more}, return_when=asyncio.FIRST_COMPLETED)
                if ask.done():
                    if more.done() and not more.cancelled() and more.result():
                        self.s.inbox.put_nowait(("text", more.result()))
                    return ask.result()
                if not more.result():
                    return await ask
                ask.cancel()
                await asyncio.gather(ask, return_exceptions=True)
                frame = await asyncio.to_thread(self.executor.look)
                self.provider.add_user(more.result(), frame)
            finally:
                for task in (ask, more):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(ask, more, return_exceptions=True)

    async def _task(self, text: str) -> None:
        self.s.state("working")
        from .select import take_task
        text = take_task(text)
        self.executor.request = text
        memory = recent_text()
        remember("user", text)
        frame = await asyncio.to_thread(self.executor.look)
        hint = await asyncio.to_thread(self.executor.elements_text)
        self.provider.add_user("\n\n".join(part for part in (memory, text, hint) if part), frame)
        close = await asyncio.to_thread(self.executor.look_marked, text)
        if close is not None:
            self.provider.add_user("Close-up of the marked region. Read the text in this image if asked.", close)
        nudged = False
        verified = False
        retries = 0
        failed = False
        acted = False
        for _ in range(self.s.settings.max_steps):
            reply = await self._ask()
            if reply.text:
                remember("assistant", reply.text)
                self.s.message(reply.text)
            if not reply.calls:
                if needs_continue(text, acted=acted) and not nudged:
                    nudged = True
                    self.provider.add_user(
                        "The task is not finished. Look at the screen and continue the same request. "
                        f"Request: {text[:600]}",
                        await asyncio.to_thread(self.executor.look))
                    continue
                if needs_retry(text, acted, failed, verified, retries):
                    retries += 1
                    verified = True
                    failed = False
                    self.provider.add_user(
                        "Look at the current screen and window title. If the request is not finished, "
                        f"continue it now. Request: {text[:600]}",
                        await asyncio.to_thread(self.executor.look))
                    continue
                return
            results, frames, broken, finished = [], [], "", False
            for call in reply.calls:
                if broken:
                    results.append((call, {"status": "skipped", "message": f"skipped because an earlier action was {broken}"}))
                    continue
                self.executor.zoom_image = None
                result = await asyncio.to_thread(self.executor.run, call.name, call.args)
                results.append((call, result))
                acted = True
                verified = False
                if self.executor.zoom_image is not None:
                    frames.append(self.executor.zoom_image)
                if result["status"] != "ok":
                    broken = result["status"]
                    if broken in ("error", "blocked"):
                        failed = True
                elif call.name == "done":
                    finished = True
                elif call.name in SCREEN_ACTIONS and call is not reply.calls[-1]:
                    await asyncio.to_thread(self.executor.controller.sleep_quiet, 0.12)
            if broken == "interrupted":
                await self.s.wait_for_user()
            note = "The user returned control; the screen may have changed." if broken == "interrupted" else ""
            if broken == "denied":
                self.provider.add_results(results, "Task closed.", [])
                self.s.message("Bekor qilindi.")
                return
            if finished and needs_retry(text, acted, failed, verified, retries):
                retries += 1
                verified = True
                failed = False
                self.provider.add_results(
                    results,
                    "Look at the current screen and window title. If the request is not finished, continue it. "
                    f"Request: {text[:600]}",
                    [await asyncio.to_thread(self.executor.look_stable)])
                continue
            if finished:
                shots = []
                if self.executor.want_screenshot:
                    shots = [await asyncio.to_thread(self.executor.look_stable)]
                    self.executor.want_screenshot = False
                self.provider.add_results(results, "Task closed.", shots)
                return
            frame = await asyncio.to_thread(self.executor.look_stable)
            hint = await asyncio.to_thread(self.executor.elements_text)
            extra = self.s.take_texts()
            said = "\n".join(f"New instruction from the user: {t}" for t in extra)
            asked = self.executor.want_screenshot
            self.executor.want_screenshot = False
            send = attach_screenshot(has_controls=bool(self.executor.visible), asked_look=asked,
                                     zoomed=bool(frames), first=False)
            # Daraxt yetarli bo'lsa rasm yuborilmaydi; kadr koordinata uchun mahalliy qoladi.
            shots = ([frame] if send else []) + frames[:1]
            self.provider.add_results(results, "\n".join(x for x in (note, said, hint) if x), shots)
        self.s.message(f"{self.s.settings.max_steps} qadamdan keyin to'xtadim. Davom ettirish uchun \"davom et\" deb yozing.")
