"""Chrome va Yandex kengaytmasi bilan mahalliy ko'prik. Faqat shu kompyuter."""
from __future__ import annotations

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class BrowserBridge:
    def __init__(self, port: int = 0):
        self.port = port
        self._jobs: queue.Queue = queue.Queue()
        self._results: dict[int, dict] = {}
        self._lock = threading.Lock()
        self._seen = threading.Event()
        self._last_poll = 0.0
        self._next_id = 0
        self._httpd: ThreadingHTTPServer | None = None

    @property
    def connected(self) -> bool:
        return self._seen.is_set() and (time.monotonic() - self._last_poll) < 6

    def start(self) -> None:
        if self._httpd:
            return
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/next":
                    self._send(404, {"ok": False})
                    return
                bridge._seen.set()
                bridge._last_poll = time.monotonic()
                try:
                    job = bridge._jobs.get(timeout=2)
                except queue.Empty:
                    job = {"id": 0, "action": "idle"}
                self._send(200, job)

            def do_POST(self):
                if self.path != "/result":
                    self._send(404, {"ok": False})
                    return
                size = int(self.headers.get("Content-Length") or 0)
                try:
                    body = json.loads(self.rfile.read(size) or b"{}")
                except ValueError:
                    self._send(400, {"ok": False})
                    return
                with bridge._lock:
                    bridge._results[int(body.get("id") or 0)] = {
                        "ok": bool(body.get("ok")),
                        "data": body.get("data") or {},
                        "error": str(body.get("error") or ""),
                    }
                self._send(200, {"ok": True})

            def _send(self, code: int, payload: dict) -> None:
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                return

        self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, daemon=True, name="brauzer").start()

    def stop(self) -> None:
        server, self._httpd = self._httpd, None
        if server:
            server.shutdown()
            server.server_close()

    def call(self, action: str, payload: dict | None = None, timeout: float = 3) -> dict:
        with self._lock:
            self._next_id += 1
            job_id = self._next_id
        self._jobs.put({"id": job_id, "action": action, "payload": payload or {}})
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._lock:
                if job_id in self._results:
                    return self._results.pop(job_id)
            time.sleep(0.02)
        return {"ok": False, "data": {}, "error": "Kengaytma javob bermadi."}


browser_bridge = BrowserBridge(17865)


def extension_source() -> Path:
    return Path(__file__).resolve().parent / "browser_extension"


def install_extension() -> Path:
    """Kengaytmani foydalanuvchi papkasiga nusxalaydi. Chrome va Yandex shu joyni yuklaydi."""
    from .config import data_dir
    dest = data_dir() / "brauzer-kengaytma"
    source = extension_source()
    if source.exists():
        dest.mkdir(parents=True, exist_ok=True)
        for item in source.iterdir():
            target = dest / item.name
            target.write_bytes(item.read_bytes())
    return dest
