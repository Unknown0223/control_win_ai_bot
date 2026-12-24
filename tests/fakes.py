"""Soxta AI serverlari: rasmiy protokol qoidalarini tekshiradi va oldindan yozilgan amallarni buyuradi."""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import websockets


class FakeLive:
    """Gemini Live. script: har bir foydalanuvchi matniga javoban bajariladigan amallar ro'yxati."""

    def __init__(self, scripts: list[list], **options):
        self.scripts = scripts          # [[(name, args), ...], ...] ichida ro'yxat ham bo'lishi mumkin (bir paketda)
        self.options = options
        self.setups, self.sent, self.results, self.texts, self.audio = [], [], [], [], b""
        self.connections = 0
        self.loop = asyncio.new_event_loop()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._main, daemon=True)
        self.thread.start()
        self.ready.wait(5)

    @property
    def url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    def _main(self):
        asyncio.set_event_loop(self.loop)

        async def start():
            self.server = await websockets.serve(self._client, "127.0.0.1", 0, max_size=None)
            self.port = self.server.sockets[0].getsockname()[1]
            self.ready.set()
        self.loop.run_until_complete(start())
        self.loop.run_forever()

    async def _client(self, ws):
        self.connections += 1
        number = self.connections
        setup = json.loads(await ws.recv())
        assert "setup" in setup
        self.setups.append(setup)
        reject = self.options.get("reject", {}).get(number)
        if reject:
            await ws.close(*reject)
            return
        await ws.send(json.dumps({"setupComplete": {}}))
        await ws.send(json.dumps({"sessionResumptionUpdate": {"newHandle": f"handle-{number}", "resumable": True}}))
        pending: list = []
        waiting: set[str] = set()
        counter = 0

        async def advance():
            nonlocal counter
            if pending:
                step = pending.pop(0)
                if step == "drop":
                    await ws.close(1011, "internal error")
                    return
                batch = step if isinstance(step, list) else [step]
                calls = []
                for name, args in batch:
                    counter += 1
                    calls.append({"id": f"c{number}-{counter}", "name": name, "args": args})
                    waiting.add(calls[-1]["id"])
                await ws.send(json.dumps({"toolCall": {"functionCalls": calls}}))
            else:
                await ws.send(json.dumps({"serverContent": {"outputTranscription": {"text": "Bajardim."}}}))
                await ws.send(json.dumps({"serverContent": {"turnComplete": True},
                                          "usageMetadata": {"totalTokenCount": 1234}}))
        async for raw in ws:
            message = json.loads(raw)
            self.sent.append(message)
            assert len(message) == 1, "bitta xabarda bitta maydon bo'lishi shart"
            if "realtimeInput" in message:
                data = message["realtimeInput"]
                if "text" in data:
                    self.texts.append(data["text"])
                    if self.scripts:
                        pending[:] = self.scripts.pop(0)
                    waiting.clear()
                    if not self.options.get("mute"):
                        await advance()
                elif "audio" in data:
                    import base64
                    self.audio += base64.b64decode(data["audio"]["data"])
            elif "toolResponse" in message:
                for response in message["toolResponse"]["functionResponses"]:
                    assert response["id"] in waiting, "noma'lum yoki takroriy javob"
                    waiting.discard(response["id"])
                    self.results.append((response["name"], response["response"]))
                if not waiting:
                    await advance()

    def close(self):
        self.loop.call_soon_threadsafe(self.loop.stop)


class FakeHTTP:
    """Gemini generateContent, OpenAI Chat Completions va Responses formatlari."""

    def __init__(self, steps: list, errors: list | None = None):
        self.steps, self.errors, self.requests = list(steps), list(errors or []), []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, dict(self.headers), body))
                if outer.errors:
                    code, payload, headers = outer.errors.pop(0)
                else:
                    try:
                        code, payload, headers = 200, outer.answer(self.path, body), {}
                    except AssertionError as error:
                        code, payload, headers = 400, {"error": {"message": f"protokol buzildi: {error}"}}, {}
                data = json.dumps(payload).encode()
                self.send_response(code)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args): ...
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()

    def answer(self, path: str, body: dict) -> dict:
        step = self.steps.pop(0) if self.steps else "Bajardim."
        calls = step if isinstance(step, list) else []
        text = step if isinstance(step, str) else ""
        base = len(self.requests) * 10
        if ":generateContent" in path:
            self.check_gemini(body)
            parts = [{"text": text}] if text else [
                {"functionCall": {"id": f"g{base + i}", "name": n, "args": a}, "thoughtSignature": "U0lH"}
                for i, (n, a) in enumerate(calls)]
            return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}]}
        if path.endswith("/chat/completions"):
            self.check_chat(body)
            message = {"role": "assistant", "content": text or None}
            if calls:
                message["tool_calls"] = [{"id": f"t{base + i}", "type": "function",
                                          "function": {"name": n, "arguments": json.dumps(a)}}
                                         for i, (n, a) in enumerate(calls)]
            return {"choices": [{"message": message, "finish_reason": "stop"}]}
        if path.endswith("/responses"):
            self.check_responses(body)
            output = [{"type": "reasoning", "id": f"rs{base}", "summary": [], "encrypted_content": "ENC"}]
            output += [{"type": "function_call", "id": f"fc{base + i}", "call_id": f"call{base + i}", "name": n,
                        "arguments": json.dumps(a), "status": "completed"} for i, (n, a) in enumerate(calls)]
            if text:
                output.append({"type": "message", "id": f"m{base}", "role": "assistant", "status": "completed",
                               "content": [{"type": "output_text", "text": text, "annotations": []}]})
            return {"id": f"resp{base}", "status": "completed", "output": output}
        raise AssertionError(f"noma'lum manzil {path}")

    @staticmethod
    def check_gemini(body):
        open_calls = []
        for content in body["contents"]:
            for part in content["parts"]:
                if "functionCall" in part:
                    assert part.get("thoughtSignature") == "U0lH", "thoughtSignature yo'qolgan"
                    open_calls.append(part["functionCall"]["id"])
                if "functionResponse" in part:
                    assert part["functionResponse"]["id"] in open_calls
                    open_calls.remove(part["functionResponse"]["id"])
        assert not open_calls, f"javobsiz chaqiruvlar {open_calls}"

    @staticmethod
    def check_chat(body):
        open_calls = []
        for message in body["messages"]:
            if message["role"] == "tool":
                assert message["tool_call_id"] in open_calls
                open_calls.remove(message["tool_call_id"])
                continue
            assert not open_calls, "tool javoblari ketma-ket kelishi shart"
            open_calls = [c["id"] for c in message.get("tool_calls") or []]
        assert not open_calls

    @staticmethod
    def check_responses(body):
        open_calls = []
        for item in body["input"]:
            if item.get("type") == "function_call":
                open_calls.append(item["call_id"])
            if item.get("type") == "function_call_output":
                assert item["call_id"] in open_calls
                open_calls.remove(item["call_id"])
        assert not open_calls


def image_count(value) -> int:
    """So'rovdagi rasmlar soni."""
    if isinstance(value, dict):
        own = 1 if "inlineData" in value or value.get("type") in ("image_url", "input_image") else 0
        return own + sum(image_count(v) for v in value.values())
    if isinstance(value, list):
        return sum(image_count(v) for v in value)
    return 0
