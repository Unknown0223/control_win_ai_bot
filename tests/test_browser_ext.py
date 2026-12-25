import json
import threading
import urllib.request

from controlwin.browser_ext import BrowserBridge
from controlwin.config import Settings
from controlwin.control import Controller
from controlwin.screen import Screen
from controlwin.tools import Executor, Hooks


def _client(port, action, payload):
    def run():
        job = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/next", timeout=3).read())
        assert job["action"] == action
        body = json.dumps({"id": job["id"], "ok": True, "data": payload}).encode()
        urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{port}/result", data=body,
            headers={"Content-Type": "application/json"}), timeout=3)
    threading.Thread(target=run, daemon=True).start()


def test_extension_click_returns_the_page_result():
    """Kengaytma ulanganida sahifadagi tugma aniq nomi bilan bosiladi."""
    bridge = BrowserBridge()
    bridge.start()
    try:
        _client(bridge.port, "click", {"clicked": "Play"})
        result = bridge.call("click", {"text": "Play"})
        assert result["ok"] is True
        assert result["data"]["clicked"] == "Play"
        assert bridge.connected is True
    finally:
        bridge.stop()


def test_page_click_asks_the_extension(monkeypatch):
    """Sahifa tugmasi sichqoncha taxmini bilan emas, kengaytma orqali bosiladi."""
    asked = {}

    def fake_call(action, payload=None, timeout=3):
        asked["action"] = action
        asked["payload"] = payload
        return {"ok": True, "data": {"clicked": payload["text"]}}

    monkeypatch.setattr("controlwin.tools.browser_bridge.call", fake_call)
    import time
    from controlwin.tools import browser_bridge
    browser_bridge._seen.set()
    browser_bridge._last_poll = time.monotonic()
    try:
        executor = Executor(Settings(save_log=False), Hooks(), Screen(), Controller())
        result = executor.run("page_click", {"text": "Play", "intent": "qo'shiqni qo'yish"})
    finally:
        browser_bridge._seen.clear()
        browser_bridge._last_poll = 0.0
    assert asked == {"action": "click", "payload": {"text": "Play"}}
    assert result["status"] == "ok"
    assert result["clicked"] == "Play"
