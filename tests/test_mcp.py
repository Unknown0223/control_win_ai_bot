"""MCP: Cursor Control Win vositalarini chaqira oladi, xavfli amal o'tmaydi."""
import threading

import numpy as np
from PIL import Image

from controlwin.config import Settings
from controlwin.mcp_server import handle
from controlwin.screen import Frame, Screen
from controlwin.tools import Executor, Hooks


def _frame():
    return Frame(Image.new("RGB", (1366, 768), "#223344"), 0, 0, 1920, 1080, np.zeros((108, 192), np.uint8))


class FakeController:
    def __init__(self):
        self.clicks = []
        self.stop = threading.Event()
        self.acting = False
        self.last_human_key = 0.0

    def begin_action(self):
        pass

    def settle(self):
        pass

    def click(self, x, y, button="left", count=1):
        self.clicks.append((x, y, button, count))

    def sleep(self, seconds):
        pass


def _executor(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "O'chirish", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "O'chirish")
    executor = Executor(Settings(save_log=False, confirm_risky=True), Hooks(), Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    return executor


def test_mcp_lists_observe_and_click(monkeypatch):
    reply = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, _executor(monkeypatch))
    names = {item["name"] for item in reply["result"]["tools"]}
    assert "observe" in names
    assert "click" in names


def test_mcp_still_refuses_a_risky_click_when_confirm_is_off(monkeypatch):
    executor = _executor(monkeypatch)
    executor.settings.confirm_risky = False
    handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "observe", "arguments": {}}}, executor)
    reply = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "click",
                               "arguments": {"element": 1, "intent": "O'chirish tugmasini bosaman",
                                             "risky": False}}}, executor)
    text = reply["result"]["content"][0]["text"]
    assert "denied" in text or "confirm" in text
    assert executor.controller.clicks == []


def test_mcp_refuses_a_risky_click_without_island_approval(monkeypatch):
    executor = _executor(monkeypatch)
    handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "observe", "arguments": {}}}, executor)
    reply = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "click",
                               "arguments": {"element": 1, "intent": "O'chirish tugmasini bosaman",
                                             "risky": True}}}, executor)
    text = reply["result"]["content"][0]["text"]
    assert "denied" in text or "confirm" in text
    assert executor.controller.clicks == []
