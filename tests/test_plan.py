"""Bitta oynadagi reja: qadamdan keyin tekshiruv."""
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
        self.typed = []
        self.stop = threading.Event()
        self.acting = False
        self.last_human_key = 0.0

    def begin_action(self):
        pass

    def settle(self):
        pass

    def click(self, x, y, button="left", count=1):
        self.clicks.append((x, y, button, count))

    def type_text(self, text):
        self.typed.append(text)

    def sleep(self, seconds):
        pass


def _executor(monkeypatch, windows):
    reads = {"n": 0}

    def ui_elements():
        index = min(reads["n"], len(windows) - 1)
        reads["n"] += 1
        return windows[index]

    monkeypatch.setattr("controlwin.tools.desktop.ui_elements", ui_elements)
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    executor = Executor(Settings(save_log=False, confirm_risky=False), Hooks(), Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    return executor


def test_run_plan_in_dry_run_does_not_say_the_plan_finished(monkeypatch):
    executor = _executor(monkeypatch, [[("tugma", "Saqlash", 60, 30)]])
    executor.settings.dry_run = True
    result = executor.run("run_plan", {
        "intent": "Saqlash",
        "steps": [{"tool": "click", "args": {"element": 1, "intent": "Saqlash"}}],
    })
    assert result.get("dry_run") is True
    assert "not performed" in (result.get("message") or "").casefold()
    assert executor.controller.clicks == []


def test_run_plan_stops_when_the_check_text_is_missing(monkeypatch):
    executor = _executor(monkeypatch, [
        [("tugma", "Saqlash", 60, 30)],
        [("tugma", "Saqlash", 60, 30)],
        [("tugma", "Bekor", 60, 30)],
    ])
    result = executor.run("run_plan", {
        "intent": "Saqlash va yozish",
        "steps": [
            {"tool": "click", "args": {"element": 1, "intent": "Saqlash"}, "check": "Saqlash"},
            {"tool": "type_text", "args": {"text": "salom", "intent": "Yozaman"}},
        ],
    })
    assert result["status"] == "error"
    assert "check" in result["message"]
    assert executor.controller.clicks == [(60, 30, "left", 1)]
    assert executor.controller.typed == []


def test_run_plan_continues_when_the_check_text_is_present(monkeypatch):
    executor = _executor(monkeypatch, [
        [("tugma", "Saqlash", 60, 30)],
        [("tugma", "Saqlash", 60, 30)],
        [("tugma", "Saqlash", 60, 30)],
        [("tugma", "Saqlash", 60, 30), ("maydon", "Matn", 80, 80)],
        [("tugma", "Saqlash", 60, 30), ("maydon", "Matn", 80, 80)],
    ])
    result = executor.run("run_plan", {
        "intent": "Saqlash va yozish",
        "steps": [
            {"tool": "click", "args": {"element": 1, "intent": "Saqlash"}, "check": "Saqlash"},
            {"tool": "type_text", "args": {"text": "salom", "intent": "Yozaman"}},
        ],
    })
    assert result["status"] == "ok"
    assert executor.controller.typed == ["salom"]
