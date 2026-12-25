"""Guide rejimi: ko'rsatadi, bosmaydi."""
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


def test_guide_mode_points_instead_of_clicking(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    drawn = []
    hooks = Hooks()
    hooks.annotate = lambda item: drawn.append(item)
    executor = Executor(Settings(save_log=False, confirm_risky=False, guide_mode=True),
                        hooks, Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    result = executor.run("click", {"element": 1, "intent": "Saqlash tugmasini ko'rsataman"})
    assert result["status"] == "ok"
    assert result.get("guide") is True
    assert executor.controller.clicks == []
    assert drawn and drawn[0]["x"] == 60 and drawn[0]["y"] == 30


def test_guide_log_says_the_click_was_not_performed(monkeypatch, tmp_path):
    monkeypatch.setenv("CONTROLWIN_HOME", str(tmp_path))
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    executor = Executor(Settings(save_log=True, confirm_risky=False, guide_mode=True),
                        Hooks(), Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    executor.run("click", {"element": 1, "intent": "Saqlash tugmasini ko'rsataman"})
    row = (tmp_path / "amallar.jsonl").read_text(encoding="utf-8")
    assert '"guide": true' in row
    assert executor.controller.clicks == []


def test_guide_mode_does_not_move_the_island(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    moved = []
    hooks = Hooks()
    hooks.make_room = lambda x, y: moved.append((x, y))
    executor = Executor(Settings(save_log=False, confirm_risky=False, guide_mode=True),
                        hooks, Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    executor.run("click", {"element": 1, "intent": "Saqlash tugmasini ko'rsataman"})
    assert moved == []
