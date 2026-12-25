"""Xavfli amal tasdig'i nishon nuqtasini oladi."""
import threading

import numpy as np
from PIL import Image

from controlwin.config import Settings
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


def test_risky_click_asks_with_the_target_point(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "O'chirish", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "O'chirish")
    asked = []
    hooks = Hooks()
    hooks.confirm = lambda reason, x=None, y=None: asked.append((reason, x, y)) or False
    executor = Executor(Settings(save_log=False, confirm_risky=True), hooks, Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    result = executor.run("click", {"element": 1, "intent": "O'chirish tugmasini bosaman", "risky": True})
    assert result["status"] == "denied"
    assert asked and asked[0][1] == 60 and asked[0][2] == 30
    assert executor.controller.clicks == []
