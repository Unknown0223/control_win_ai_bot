"""Jonli dvigatel: ekran videosi va ovoz bitta WebSocket orqali uzluksiz ketadi (Gemini Live API)."""
from __future__ import annotations

import asyncio
import base64
import json
import re
import threading
import time

import websockets
from websockets.exceptions import ConnectionClosed, InvalidStatus

from .audio import AudioError, Speaker
from .config import THINKING
from .memory import recent_text, remember
from .prompt import system_prompt
from .providers import ProviderError, explain
from .screen import difference
from .speech_local import iter_uzbek_pcm, synthesize_uzbek
from .tools import TOOLS

_ACTION = re.compile(
    r"och|yop|qil|ber|o.?chir|ovoz|tab|youtube|brauzer|sahifa|close|open|volume|click",
    re.I)
_READ = re.compile(r"o['\u02bb\u02bc’`]?\s*qi|oqib|\boqi\b|read|прочит", re.I)
_CLICKY = re.compile(r"\b(bos|click|och|yop|qo['\u02bb\u02bc’`]?y|play)\b", re.I)


def needs_continue(request: str, acted: bool) -> bool:
    """Harakat so'ralgan, lekin birorta amal bo'lmasa, vazifa tugamagan."""
    if acted:
        return False
    text = (request or "").strip()
    if not text or text.endswith("?"):
        return False
    if _READ.search(text) and not _CLICKY.search(text):
        return False
    return bool(_ACTION.search(text))


RETRY_LIMIT = 4


def needs_retry(request: str, acted: bool, failed: bool, verified: bool, retries: int) -> bool:
    """Amal qilingan bo'lsa ham ekranda natija ko'rinmasa, qayta uriniladi."""
    if retries >= RETRY_LIMIT:
        return False
    text = (request or "").strip()
    if not text or text.endswith("?") or not _ACTION.search(text):
        return False
    if _READ.search(text) and not _CLICKY.search(text):
        return False
    if failed:
        return True
    return bool(acted) and not verified

LIVE_TOOLS = [t for t in TOOLS if t["name"] not in ("say", "done")]
IDLE_CLOSE = 45         # jim turganda ulanishni yopish (bepul limitni tejaydi), soniya
REPLY_LIMIT = 60        # AI shuncha soniya jim qolsa, kutish to'xtatiladi
KEEPALIVE = 60          # server 120 soniya jimlikdan keyin uzadi


class LiveEngine:
    def __init__(self, session, preset: dict):
        self.s = session
        self.preset = preset
        self.executor = session.executor
        self.executor.mapper.mode = preset["coords"]
        self.speaker = session.speaker = Speaker()
        self.handle: str | None = None      # seansni davom ettirish kaliti
        self.ws = None
        self.cancelled: set[str] = set()
        self.calls: asyncio.Queue = asyncio.Queue()
        self.last_request = ""
        self.unfinished = False
        self.last_activity = time.monotonic()
        self.last_sent = 0.0
        self.last_signature = None
        self.transcript = ""
        self.user_words = ""
        self.sound_broken = False
        self.held = False       # foydalanuvchi boshqaruvni olgan, "Davom etish" kutilmoqda
        self.last_server = time.monotonic()
        self.simple = 0         # 0 = to'liq sozlama, 1-2 = soddalashtirilgan
        self._send_lock: asyncio.Lock | None = None
        self.acted = False
        self.nudged = False
        self.failed = False
        self.verified = False
        self.retries = 0
        self.finish_after_act = False
        self._gemini_pcm = bytearray()
        self._speak_gen = 0

    # --- ulanish --------------------------------------------------------------------
    def setup(self) -> dict:
        thinking = self.preset.get("thinking") or ""
        if self.simple >= 2:
            thinking = ""
        tools = LIVE_TOOLS if thinking or self.simple else [dict(t, behavior="BLOCKING") for t in LIVE_TOOLS]
        generation = {
            "responseModalities": ["AUDIO"], "mediaResolution": "MEDIA_RESOLUTION_HIGH",
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.s.settings.voice_name}},
                "languageCode": "uz",
            },
        }
        if thinking:
            generation["thinkingConfig"] = {"thinkingLevel": thinking.upper()}
        window = {"slidingWindow": {}}
        if self.simple:         # server biror qo'shimcha sozlamani rad etdi: soddaroq so'rov
            generation = {"responseModalities": ["AUDIO"]}
        else:                   # bepul limit daqiqasiga 65 000 token: kontekst kichik ushlanadi
            window = {"triggerTokens": "16000", "slidingWindow": {"targetTokens": "6000"}}
        return {"setup": {
            "model": f"models/{self.preset['model']}",
            "generationConfig": generation,
            "systemInstruction": {"parts": [{"text": system_prompt(self.s.settings, True, self.preset["coords"])}]},
            "tools": [{"functionDeclarations": tools}],
            "inputAudioTranscription": {
                "languageCodes": ["uz-UZ"],
                "customVocabulary": [
                    "Yordamchi", "qo'yib ber", "o'qib ber", "ochib ber", "yopib qo'y",
                    "to'xtat", "YouTube", "Telegram",
                ],
            },
            "outputAudioTranscription": {},
            "contextWindowCompression": window,
            "sessionResumption": {"handle": self.handle} if self.handle else {},
        }}

    def url(self) -> str:
        return (f"{self.preset['base_url']}/ws/google.ai.generativelanguage.v1beta.GenerativeService."
                f"BidiGenerateContent?key={self.preset['key']}")

    async def run(self) -> None:
        self.s.state("listening")
        failures = 0
        first: tuple[str, object] | None = None
        try:
            while True:
                if self.held:       # pauza paytida aloqa uzilgan: ruxsatsiz davom ettirilmaydi
                    await self.s.wait_for_user()
                    self.held = False
                if first is None and not self.unfinished:
                    first = await self._wait_for_reason()
                    if first and first[0] == "text":    # ulanib bo'lmasa ham buyruq yo'qolmasin
                        self.last_request, self.unfinished = first[1], True
                self.s.state("connecting")
                started = time.monotonic()
                try:
                    await self._session(first)
                    first = None        # jimlik sababli yopildi yoki server almashtirdi
                    failures = failures + 1 if time.monotonic() - started < 3 else 0
                    if failures > 4:
                        raise ProviderError("Gemini ulanishni qayta-qayta yopyapti.", "network")
                    self.s.state("listening")
                    continue
                except (ConnectionClosed, InvalidStatus, OSError, asyncio.TimeoutError) as error:
                    problem = self._classify(error)
                    if self.ws is None:         # sozlash bosqichida rad etildi
                        self.handle = None
                        if problem.kind == "setup" and self.simple < 2:
                            self.simple += 1
                            continue
                    elif time.monotonic() - started > 5:
                        first, failures = None, 0
                    if problem.kind in ("auth", "model", "quota", "setup"):
                        raise problem from error
                    if problem.kind == "resume":
                        self.handle = None
                    failures += 1
                    if failures > 4:
                        raise problem from error
                    self.s.status("Qayta ulanmoqda")
                    await asyncio.sleep(min(2 ** failures * 0.4, 6))
                finally:
                    self.ws = None
        finally:
            self.speaker.close()

    async def _wait_for_reason(self):
        while True:
            if self.s.mic_on:
                return None
            try:
                return await asyncio.wait_for(self.s.inbox.get(), 0.2)
            except asyncio.TimeoutError:
                continue

    def _classify(self, error: BaseException) -> ProviderError:
        if isinstance(error, InvalidStatus):
            return explain(error.response.status_code, (error.response.body or b"").decode("utf-8", "replace"))
        if isinstance(error, ConnectionClosed):
            reason, code = (error.rcvd.reason, error.rcvd.code) if error.rcvd else ("", 0)
            low = reason.lower()
            if "handle" in low or "resum" in low or "session not found" in low:
                return ProviderError(reason, "resume")
            if "api key" in low or "unregistered" in low or "permission" in low or "credential" in low:
                return explain(403, reason)
            if "quota" in low or "resource" in low or "rate limit" in low or "exceeded" in low:
                return explain(429, reason)
            if "not found" in low or "is not supported for bidi" in low:
                return explain(404, reason)
            if code == 1007 or code == 1008 and "inactivity" not in low:
                return ProviderError(f"Gemini so'rovni rad etdi: {reason}", "setup")
            return ProviderError(f"Aloqa uzildi ({code or 'tarmoq'}). {reason}".strip(), "network")
        return ProviderError("Internet yoki Gemini serveri bilan aloqa yo'q.", "network")

    async def _session(self, first) -> None:
        async with websockets.connect(self.url(), max_size=None, open_timeout=20, close_timeout=2,
                                      ping_interval=20) as ws:
            await ws.send(json.dumps(self.setup()))
            while True:
                message = json.loads(await asyncio.wait_for(ws.recv(), 25))
                if "setupComplete" in message:
                    break
            self.ws = ws
            self.cancelled.clear()
            self.calls = asyncio.Queue()
            self.last_signature, self.last_activity = None, time.monotonic()
            self.last_server = time.monotonic()
            self.s.state("listening")
            if first and first[0] == "text":
                await self.send_text(first[1])
            elif self.unfinished and self.last_request:
                await self.send_text("The connection was restored. If this request is not finished, look at the "
                                     f"screen and continue it: {self.last_request}", remember_user=False)
            else:       # ovozli rejim: AI ekranni birinchi so'zdanoq ko'rib tursin
                await self._send_frame(await asyncio.to_thread(self.executor.look))
            tasks = [asyncio.create_task(t) for t in
                     (self._receive(ws), self._act(ws), self._watch(ws), self._user(), self._mic(ws))]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    # --- yuborish ----------------------------------------------------------------------
    async def _send(self, payload: dict) -> None:
        if self._send_lock is None:
            self._send_lock = asyncio.Lock()
        async with self._send_lock:
            self.last_sent = time.monotonic()
            await self.ws.send(json.dumps(payload))

    async def _wait_until_idle(self) -> None:
        """Oldingi katta vazifa tugamaguncha keyingi buyruq yuborilmaydi."""
        while self.unfinished or self.acting or not self.calls.empty():
            await asyncio.sleep(0.05)

    async def _send_frame(self, frame, remember: bool = True) -> None:
        if remember:
            self.last_signature = frame.signature
        data = await asyncio.to_thread(frame.b64)
        await self._send({"realtimeInput": {"video": {"data": data, "mimeType": "image/jpeg"}}})

    async def send_text(self, text: str, remember_user: bool = True) -> None:
        self.last_activity = time.monotonic()
        self.last_request, self.unfinished = text, True
        self.acted = self.nudged = False
        self.failed = False
        self.verified = False
        self.retries = 0
        self.executor.request = text
        memory = recent_text()
        if remember_user:
            remember("user", text)
        self.s.state("working")
        self.s.status(THINKING)
        self._stop_speech()
        frame = await asyncio.to_thread(self.executor.look)
        hint = await asyncio.to_thread(self.executor.elements_text)
        await self._send_frame(frame)
        close = await asyncio.to_thread(self.executor.look_marked, text)
        if close is not None:
            await self._send_frame(close, remember=False)
        payload = "\n\n".join(part for part in (memory, text, hint) if part)
        await self._send({"realtimeInput": {"text": payload.strip()}})

    async def _user(self) -> None:
        while True:
            await self._wait_until_idle()
            kind, value = await self.s.inbox.get()
            if kind == "text":
                await self.send_text(value)

    async def _mic(self, ws) -> None:
        """Mikrofon. AI gapirayotganda (naushnik bo'lmasa) o'z ovozini eshitmasligi uchun jimlik yuboriladi."""
        was_on = False
        while True:
            chunk = await self.s.mic_chunks.get()
            if chunk is None:
                if was_on:
                    await self._send({"realtimeInput": {"audioStreamEnd": True}})
                was_on = False
                continue
            was_on = True
            if self.speaker.playing and not self.s.settings.headphones:
                chunk = b"\0" * len(chunk)
            await self._send({"realtimeInput": {"audio": {
                "data": base64.b64encode(chunk).decode("ascii"), "mimeType": "audio/pcm;rate=16000"}}})

    async def _watch(self, ws) -> None:
        """Ekran videosi: soniyasiga 1 kadrgacha, faqat o'zgarish bo'lsa. Jimlikda ulanishni yopadi."""
        while True:
            await asyncio.sleep(1.0)
            now = time.monotonic()
            busy = self.unfinished or not self.calls.empty()
            if not self.s.mic_on and not self.s.paused and not busy and now - self.last_activity > IDLE_CLOSE:
                return      # _session tugaydi, keyingi buyruqda qayta ulanadi
            if self.acting and not (self.s.paused and now - self.last_sent > KEEPALIVE):
                continue    # amal paytida kadrni _act o'zi yuboradi
            if self.unfinished and not self.acting and now - max(self.last_server, self.last_activity) > REPLY_LIMIT:
                self.unfinished = False
                self.s.error("AI javob bermayapti. Buyruqni qayta yuboring.")
                self.s.state("listening")
            # Jim kutishda video yuborilmaydi: limit faqat ish yoki mikrofon paytida.
            if not busy and not self.s.mic_on:
                continue
            await asyncio.to_thread(self.executor.screen.follow_active)
            frame = await asyncio.to_thread(self.executor.screen.grab)
            changed = difference(self.last_signature, frame.signature) > 0.004
            if (changed and (busy or now - self.last_activity < 60)) or now - self.last_sent > KEEPALIVE:
                if not self.acting or self.s.paused:
                    self.executor.mapper.frame = frame
                    await self._send_frame(frame)

    # --- amallar ------------------------------------------------------------------------
    acting = False

    async def _act(self, ws) -> None:
        while True:
            batch = await self.calls.get()
            self.acting = True
            self.s.state("working")
            responses, extra, broken, interrupted = [], [], "", False
            try:
                for call in batch:
                    call_id, name = call.get("id", ""), call.get("name", "")
                    if call_id in self.cancelled:
                        continue
                    if broken:
                        result = {"status": "skipped", "message": f"an earlier action was {broken}"}
                    else:
                        self.executor.zoom_image = None
                        result = await asyncio.to_thread(self.executor.run, name, call.get("args"))
                        if self.executor.zoom_image is not None:
                            extra.append(self.executor.zoom_image)
                        if result["status"] != "ok":
                            broken = result["status"]
                            interrupted = interrupted or broken == "interrupted"
                            if broken in ("error", "blocked"):
                                self.failed = True
                    responses.append({"id": call_id, "name": name, "response": result})
                if interrupted:
                    self.held = True
                    await self.s.wait_for_user()
                    self.held = False
                    self.s.state("working")
                self.last_activity = time.monotonic()
                responses = [r for r in responses if r["id"] not in self.cancelled]
                if not responses:
                    continue
                await self._send_frame(await asyncio.to_thread(self.executor.look_stable))
                if extra:
                    await self._send_frame(extra[0])     # zoom bo'lsa bitta yaqin rasm
                hint = await asyncio.to_thread(self.executor.elements_text)
                if hint:
                    responses[-1]["response"]["screen_info"] = hint
                if self.last_request:       # eski kontekst o'chirilganda ham vazifa unutilmasin
                    responses[-1]["response"]["user_request"] = self.last_request[:600]
                await self._send({"toolResponse": {"functionResponses": responses}})
                self.s.status(THINKING)
            finally:
                self.acting = False
                if self.finish_after_act and self.calls.empty():
                    self.finish_after_act = False
                    self._end_turn()

    # --- qabul qilish ----------------------------------------------------------------------
    async def _receive(self, ws) -> None:
        async for raw in ws:
            message = json.loads(raw)
            self.last_server = time.monotonic()
            if "toolCall" in message:
                self.unfinished = True
                self.acted = True
                self.verified = False
                if self.last_request:
                    remember("user", self.last_request)
                self.calls.put_nowait(message["toolCall"].get("functionCalls") or [])
            if "toolCallCancellation" in message:
                self.cancelled |= set(message["toolCallCancellation"].get("ids") or [])
            if "serverContent" in message:
                self._content(message["serverContent"])
            update = message.get("sessionResumptionUpdate") or {}
            if update.get("resumable") and update.get("newHandle"):
                self.handle = update["newHandle"]
            if "usageMetadata" in message:
                self.s.usage(int(message["usageMetadata"].get("totalTokenCount") or 0))
            if "goAway" in message:
                await self._drain()
                return
        # Server ulanishni oddiy yopdi: vazifa tugamagan bo'lsa run() qayta ulanadi.

    async def _drain(self) -> None:
        end = time.monotonic() + 20
        while (self.acting or not self.calls.empty()) and time.monotonic() < end:
            await asyncio.sleep(0.1)

    def _content(self, content: dict) -> None:
        for part in (content.get("modelTurn") or {}).get("parts") or []:
            data = (part.get("inlineData") or {}).get("data")
            if data and self.s.settings.voice_reply and not self.sound_broken:
                self._gemini_pcm += base64.b64decode(data)
        heard = (content.get("inputTranscription") or {}).get("text")
        if heard:
            self.last_activity = time.monotonic()
            if not self.user_words:
                self.acted = self.nudged = False
                self.failed = False
                self.verified = False
                self.retries = 0
            self.user_words += heard
            from .select import peek_task
            previous = self.last_request
            self.last_request, self.unfinished = peek_task(self.user_words.strip()), True
            self.executor.request = self.last_request
            self.s.heard(self.last_request)
            if "User marked" in self.last_request and self.last_request != previous and self.ws:
                asyncio.create_task(self._send_marked_closeup())
        said = (content.get("outputTranscription") or {}).get("text")
        if said:
            self.transcript += said
            self.s.message(self.transcript.strip(), partial=True)
        if content.get("interrupted"):
            self._stop_speech()
        if content.get("turnComplete"):
            spoken = self.transcript.strip()
            if spoken:
                self.s.message(spoken)
                remember("assistant", spoken)
                if self.s.settings.voice_reply and not content.get("interrupted"):
                    self._speak_uzbek(spoken)
            elif self._gemini_pcm and self.s.settings.voice_reply and not content.get("interrupted"):
                self._play_pcm(bytes(self._gemini_pcm))
                self._gemini_pcm.clear()
            if self.last_request and self.user_words:
                remember("user", self.last_request)
                from .select import clear
                clear()
            self.transcript = self.user_words = ""
            running = self.acting or not self.calls.empty() or content.get("interactionStatus") == "IN_PROGRESS"
            if content.get("interrupted"):
                return
            if running:
                self.finish_after_act = True
                return
            self._end_turn()

    def _stop_speech(self) -> None:
        self._speak_gen += 1
        self._gemini_pcm.clear()
        self.speaker.flush()

    def _play_pcm(self, pcm: bytes) -> None:
        if not pcm or self.sound_broken:
            return
        try:
            self.speaker.play(pcm)
        except AudioError as error:
            self.sound_broken = True
            self.s.error(f"{error} Javoblar matnda ko'rsatiladi.")

    async def _send_marked_closeup(self) -> None:
        close = await asyncio.to_thread(self.executor.look_marked, self.last_request)
        if close is not None and self.ws:
            await self._send_frame(close, remember=False)

    def _speak_uzbek(self, text: str) -> None:
        gen = self._speak_gen
        fallback = bytes(self._gemini_pcm)
        self._gemini_pcm.clear()

        def run() -> None:
            played = False
            try:
                for pcm in iter_uzbek_pcm(text):
                    if gen != self._speak_gen:
                        return
                    if pcm:
                        self._play_pcm(pcm)
                        if any(pcm):
                            played = True
            except Exception:
                played = False
            if not played and gen == self._speak_gen:
                try:
                    pcm = synthesize_uzbek(text)
                except Exception:
                    pcm = fallback
                self._play_pcm(pcm)

        threading.Thread(target=run, daemon=True, name="uzbek-ovoz").start()

    def _end_turn(self) -> None:
        if needs_continue(self.last_request, self.acted) and not self.nudged:
            self.nudged = True
            self.unfinished = True
            asyncio.create_task(self._nudge(False))
            return
        if needs_retry(self.last_request, self.acted, self.failed, self.verified, self.retries):
            self.retries += 1
            self.verified = True
            self.failed = False
            self.unfinished = True
            asyncio.create_task(self._nudge(True))
            return
        self.unfinished = False
        self.last_activity = time.monotonic()
        self.s.state("listening")

    async def _nudge(self, verify: bool) -> None:
        check = ("Look at the current screen and window title. "
                 "If the request is not finished, continue it now. "
                 "Say it is done only after the screen shows the result. "
                 if verify else
                 "The task is not finished. Look at the screen and continue the same request. ")
        await self._send({"realtimeInput": {"text":
            check + "Do not repeat the previous spoken answer. "
            f"Request: {self.last_request[:600]}"}})


async def test_live(settings, preset: dict) -> None:
    """Sozlamalardagi "Tekshirish": ulanadi, setupComplete kutadi va yopadi."""
    class _Quiet:
        pass

    quiet = _Quiet()
    quiet.settings = settings
    quiet.executor = _Quiet()
    quiet.executor.mapper = _Quiet()
    engine = LiveEngine(quiet, preset)
    for engine.simple in (0, 1, 2):
        try:
            async with websockets.connect(engine.url(), max_size=None, open_timeout=15, close_timeout=2) as ws:
                await ws.send(json.dumps(engine.setup()))
                while "setupComplete" not in json.loads(await asyncio.wait_for(ws.recv(), 20)):
                    pass
                return
        except (ConnectionClosed, InvalidStatus, OSError, asyncio.TimeoutError) as error:
            problem = engine._classify(error)
            if problem.kind != "setup" or engine.simple == 2:
                raise problem from error
