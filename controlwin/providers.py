"""Bosqichli rejim uchun AI provayderlar: Gemini, OpenAI Chat Completions va OpenAI Responses."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field

import httpx

from .screen import Frame
from .tools import TOOLS


class ProviderError(Exception):
    """Foydalanuvchiga ko'rsatiladigan tushunarli xato."""

    def __init__(self, message: str, kind: str = "other"):
        super().__init__(message)
        self.kind = kind        # auth | quota | model | network | other


@dataclass
class Call:
    id: str
    name: str
    args: dict


@dataclass
class Reply:
    text: str = ""
    calls: list[Call] = field(default_factory=list)


def explain(status: int, body: str) -> ProviderError:
    try:
        data = json.loads(body)
        if isinstance(data, list):
            data = data[0]
        error = data.get("error", data)
        detail = error.get("message", "") if isinstance(error, dict) else str(error)
    except (ValueError, AttributeError, IndexError):
        detail = body
    detail = re.sub(r"\s+", " ", str(detail))[:220]
    low = detail.lower()
    if status in (401, 403) or "api key not valid" in low or "api_key_invalid" in low or "unregistered callers" in low:
        return ProviderError(f"API kalit qabul qilinmadi. Sozlamalarda tekshiring. ({detail})", "auth")
    if status == 402:
        return ProviderError(f"Hisobda mablag' yetarli emas. ({detail})", "quota")
    if status == 429 or "resource_exhausted" in low or "quota" in low:
        return ProviderError(f"Bepul limit tugadi yoki so'rov juda tez-tez yuborildi. ({detail})", "quota")
    if status == 404:
        return ProviderError(f"Model topilmadi. Sozlamalarda model nomini tekshiring. ({detail})", "model")
    if status >= 500:
        return ProviderError(f"AI serveri vaqtincha ishlamayapti ({status}).", "network")
    return ProviderError(f"AI xatosi {status}: {detail}", "other")


class Provider:
    """Suhbat tarixini protokol formatida saqlaydi. Eski skrinshotlar tarixdan olib tashlanadi."""

    keep_images = 2

    def __init__(self, preset: dict, system: str, client: httpx.AsyncClient | None = None):
        self.preset = preset
        self.system = system
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(90, connect=15))
        self.history: list[dict] = []

    async def close(self) -> None:
        await self.client.aclose()

    async def _post(self, url: str, headers: dict, body: dict) -> dict:
        delay = 2.0
        for attempt in range(4):
            try:
                response = await self.client.post(url, headers=headers, json=body)
            except httpx.TimeoutException:
                error = ProviderError("AI javob bermadi (vaqt tugadi).", "network")
            except httpx.HTTPError as exc:
                error = ProviderError(f"Internet yoki server bilan aloqa yo'q ({type(exc).__name__}).", "network")
            else:
                if response.status_code == 200:
                    try:
                        return response.json()
                    except ValueError:
                        error = ProviderError("AI noto'g'ri javob qaytardi.", "network")
                else:
                    error = explain(response.status_code, response.text)
                    if response.status_code == 429:
                        wait = _retry_after(response)
                        if wait is not None and wait > 40:
                            raise error         # kunlik limit: kutish foydasiz
                        delay = max(delay, wait or 0)
            if error.kind not in ("network", "quota") or attempt == 3:
                raise error
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)
        raise AssertionError("unreachable")

    # Quyidagilarni har bir protokol o'zi bajaradi
    def add_user(self, text: str, frame: Frame | None) -> None: raise NotImplementedError
    def add_results(self, results: list[tuple[Call, dict]], text: str, frames: list[Frame]) -> None: raise NotImplementedError
    async def ask(self) -> Reply: raise NotImplementedError


def _retry_after(response: httpx.Response) -> float | None:
    header = response.headers.get("retry-after", "")
    if re.fullmatch(r"\d+(\.\d+)?", header):
        return float(header)
    if re.search(r"per ?day|PerDay|daily", response.text, re.I):
        return 3600.0
    match = re.search(r'"retryDelay":\s*"([\d.]+)s"', response.text) or \
        re.search(r"(?:retry|try again) in ([\d.]+) ?s", response.text, re.I)
    return float(match.group(1)) if match else None


def _args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


class GeminiProvider(Provider):
    def _image(self, frame: Frame) -> dict:
        return {"inlineData": {"mimeType": "image/jpeg", "data": frame.b64()}}

    def _trim(self) -> None:
        seen = 0
        for content in reversed(self.history):
            for i in range(len(content["parts"]) - 1, -1, -1):
                part = content["parts"][i]
                if "inlineData" in part:
                    seen += 1
                    if seen > self.keep_images:
                        content["parts"][i] = {"text": "[older screenshot removed]"}
                elif part.get("functionResponse", {}).get("parts"):
                    seen += len(part["functionResponse"]["parts"])
                    if seen > self.keep_images:
                        del part["functionResponse"]["parts"]

    def add_user(self, text, frame):
        parts = [{"text": text}]
        if frame:
            parts.append(self._image(frame))
        self.history.append({"role": "user", "parts": parts})

    def add_results(self, results, text, frames):
        parts = []
        for call, result in results:
            response = {"name": call.name, "response": dict(result)}
            if call.id:
                response["id"] = call.id
            parts.append({"functionResponse": response})
        last = parts[-1]["functionResponse"]
        if text:
            last["response"]["screen_info"] = text
        if frames:      # rasmli javobning rasmiy shakli (Gemini 3 va undan yangi)
            last["parts"] = [self._image(f) for f in frames]
        self.history.append({"role": "user", "parts": parts})

    async def ask(self):
        self._trim()
        body = {
            "systemInstruction": {"parts": [{"text": self.system}]},
            "contents": self.history,
            "tools": [{"functionDeclarations": TOOLS}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
        }
        level = self.preset.get("thinking", "low")
        if level:
            body["generationConfig"] = {"thinkingConfig": {"thinkingLevel": level}}
        url = f"{self.preset['base_url']}/v1beta/models/{self.preset['model']}:generateContent"
        try:
            data = await self._post(url, {"x-goog-api-key": self.preset["key"]}, body)
        except ProviderError as error:
            if "thinking" in str(error).lower() and level:
                self.preset["thinking"] = ""        # bu model thinkingLevel'ni bilmaydi
                return await self.ask()
            raise
        candidates = data.get("candidates") or []
        content = candidates[0].get("content", {}) if candidates else {}
        parts = content.get("parts") or []
        if not parts:
            why = (data.get("promptFeedback") or {}).get("blockReason") or \
                (candidates[0].get("finishReason") if candidates else "bo'sh javob")
            raise ProviderError(f"AI javob bermadi: {why}")
        # Imzolar (thoughtSignature) yo'qolmasligi uchun javob o'zgartirilmasdan saqlanadi.
        self.history.append({"role": "model", "parts": parts})
        reply = Reply(text="".join(p.get("text", "") for p in parts if not p.get("thought")).strip())
        for part in parts:
            if "functionCall" in part:
                fc = part["functionCall"]
                reply.calls.append(Call(fc.get("id", ""), fc.get("name", ""), _args(fc.get("args"))))
        return reply


class ChatProvider(Provider):
    """OpenRouter, Groq, Ollama, LM Studio va boshqa OpenAI formatidagi xizmatlar."""

    def _image(self, frame: Frame) -> dict:
        return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + frame.b64()}}

    def _trim(self):
        seen = 0
        for message in reversed(self.history):
            if isinstance(message.get("content"), list):
                for i in range(len(message["content"]) - 1, -1, -1):
                    if message["content"][i].get("type") == "image_url":
                        seen += 1
                        if seen > self.keep_images:
                            message["content"][i] = {"type": "text", "text": "[older screenshot removed]"}

    def add_user(self, text, frame):
        content = [{"type": "text", "text": text}]
        if frame:
            content.append(self._image(frame))
        self.history.append({"role": "user", "content": content})

    def add_results(self, results, text, frames):
        for call, result in results:
            self.history.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(result, ensure_ascii=False)})
        content = [{"type": "text", "text": text or "Current screen:"}] + [self._image(f) for f in frames]
        self.history.append({"role": "user", "content": content})

    async def ask(self):
        self._trim()
        body = {
            "model": self.preset["model"],
            "messages": [{"role": "system", "content": self.system}] + self.history,
            "tools": [{"type": "function", "function": t} for t in TOOLS],
        }
        headers = {"Authorization": f"Bearer {self.preset['key']}"} if self.preset["key"] else {}
        data = await self._post(f"{self.preset['base_url']}/chat/completions", headers, body)
        if not data.get("choices"):
            raise explain(int((data.get("error") or {}).get("code") or 500)
                          if str((data.get("error") or {}).get("code", "")).isdigit() else 500, json.dumps(data))
        message = data["choices"][0].get("message") or {}
        saved = {"role": "assistant", "content": message.get("content") or ""}
        calls = message.get("tool_calls") or []
        for i, call in enumerate(calls):
            call["id"] = call.get("id") or f"call_{len(self.history)}_{i}"
        if calls:
            saved["tool_calls"] = calls
        for extra in ("reasoning_details", "reasoning_content"):
            if message.get(extra):
                saved[extra] = message[extra]
        self.history.append(saved)
        text = message.get("content") or ""
        if isinstance(text, list):
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        return Reply(text.strip(), [Call(c["id"], c["function"]["name"], _args(c["function"].get("arguments")))
                                    for c in calls])


class ResponsesProvider(Provider):
    """OpenAI Responses API: GPT-6.1 Terra amal chaqirishni faqat shu yerda qo'llaydi."""

    def _image(self, frame: Frame) -> dict:
        return {"type": "input_image", "image_url": "data:image/jpeg;base64," + frame.b64(82), "detail": "high"}

    def _trim(self):
        seen = 0
        for item in reversed(self.history):
            if item.get("role") == "user":
                for i in range(len(item["content"]) - 1, -1, -1):
                    if item["content"][i].get("type") == "input_image":
                        seen += 1
                        if seen > self.keep_images:
                            item["content"][i] = {"type": "input_text", "text": "[older screenshot removed]"}

    def add_user(self, text, frame):
        content = [{"type": "input_text", "text": text}]
        if frame:
            content.append(self._image(frame))
        self.history.append({"role": "user", "content": content})

    def add_results(self, results, text, frames):
        for call, result in results:
            self.history.append({"type": "function_call_output", "call_id": call.id,
                                 "output": json.dumps(result, ensure_ascii=False)})
        self.history.append({"role": "user", "content": [
            {"type": "input_text", "text": text or "Current screen:"}] + [self._image(f) for f in frames]})

    async def ask(self):
        self._trim()
        body = {
            "model": self.preset["model"], "instructions": self.system, "input": self.history,
            "tools": [{"type": "function", "strict": False, **t} for t in TOOLS],
            "reasoning": {"effort": self.preset.get("thinking") or "low"},
            "include": ["reasoning.encrypted_content"], "store": False,
        }
        data = await self._post(f"{self.preset['base_url']}/responses",
                                {"Authorization": f"Bearer {self.preset['key']}"}, body)
        output = data.get("output") or []
        self.history += output
        reply = Reply()
        for item in output:
            if item.get("type") == "function_call":
                reply.calls.append(Call(item["call_id"], item["name"], _args(item.get("arguments"))))
            elif item.get("type") == "message":
                reply.text += "".join(p.get("text", "") for p in item.get("content", []))
        reply.text = reply.text.strip()
        return reply


def make_provider(preset: dict, system: str, client: httpx.AsyncClient | None = None) -> Provider:
    return {"gemini": GeminiProvider, "openai_chat": ChatProvider,
            "openai_responses": ResponsesProvider}[preset["protocol"]](preset, system, client)


async def transcribe(settings, wav: bytes, client: httpx.AsyncClient) -> str:
    """Ovozni matnga aylantirish. Avval kompyuterning o'zi, keyin AI (limit tejash)."""
    import base64
    from .speech_local import transcribe_wav
    local = await asyncio.to_thread(transcribe_wav, wav)
    if local:
        return local
    gemini_key = settings.key("gemini_live")
    current = settings.preset()
    if gemini_key:
        base = settings.preset("gemini_lite")["base_url"]
        response = await client.post(
            f"{base}/v1beta/models/gemini-transcribe-1:generateContent",
            headers={"x-goog-api-key": gemini_key},
            json={"contents": [{"parts": [{"inlineData": {
                "mimeType": "audio/wav", "data": base64.b64encode(wav).decode("ascii")}}]}]})
        if response.status_code != 200:
            raise explain(response.status_code, response.text)
        candidates = response.json().get("candidates") or [{}]
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts).strip()
    if current["name"] == "openai" and current["key"]:
        response = await client.post(
            f"{current['base_url']}/audio/transcriptions",
            headers={"Authorization": f"Bearer {current['key']}"},
            data={"model": "gpt-transcribe"}, files={"file": ("ovoz.wav", wav, "audio/wav")})
        if response.status_code != 200:
            raise explain(response.status_code, response.text)
        return str(response.json().get("text", "")).strip()
    raise ProviderError("Ovoz bilan ishlash uchun Gemini yoki OpenAI kaliti kerak. Hozircha matn yozing.", "auth")
