"""Raqamlangan boshqaruv daraxti va element bilan bosish."""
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


def _executor():
    executor = Executor(Settings(save_log=False, confirm_risky=False), Hooks(), Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    return executor


def test_elements_text_numbers_controls(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("maydon", "Ism", 110, 215), ("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    text = _executor().elements_text()
    assert '1 maydon "Ism"' in text
    assert '2 tugma "Saqlash"' in text
    assert "Controls in the active window" in text


def test_click_by_element_hits_the_control_center(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("maydon", "Ism", 110, 215), ("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    executor = _executor()
    executor.elements_text()
    result = executor.run("click", {"element": 2, "intent": "Saqlash tugmasini bosaman"})
    assert result["status"] == "ok"
    assert executor.controller.clicks == [(60, 30, "left", 1)]


def test_click_by_element_stops_when_the_control_changed(monkeypatch):
    reads = {"n": 0}

    def ui_elements():
        reads["n"] += 1
        if reads["n"] == 1:
            return [("tugma", "Saqlash", 60, 30)]
        return [("tugma", "O'chirish", 60, 30)]

    monkeypatch.setattr("controlwin.tools.desktop.ui_elements", ui_elements)
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "O'chirish")
    executor = _executor()
    executor.elements_text()
    result = executor.run("click", {"element": 1, "intent": "Saqlash tugmasini bosaman"})
    assert result["status"] == "error"
    assert "changed or disappeared" in result["message"]
    assert executor.controller.clicks == []


def test_dry_run_does_not_click(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    executor = _executor()
    executor.settings.dry_run = True
    executor.elements_text()
    result = executor.run("click", {"element": 1, "intent": "Saqlash tugmasini bosaman"})
    assert result["status"] == "ok"
    assert result.get("dry_run") is True
    assert executor.controller.clicks == []


def test_dry_run_log_says_the_click_was_not_performed(monkeypatch, tmp_path):
    monkeypatch.setenv("CONTROLWIN_HOME", str(tmp_path))
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    executor = Executor(Settings(save_log=True, confirm_risky=False, dry_run=True),
                        Hooks(), Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    executor.run("click", {"element": 1, "intent": "Saqlash tugmasini bosaman"})
    row = (tmp_path / "amallar.jsonl").read_text(encoding="utf-8")
    assert '"dry_run": true' in row
    assert executor.controller.clicks == []


def test_dry_run_does_not_move_the_island(monkeypatch):
    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 60, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    monkeypatch.setattr("controlwin.tools.desktop.active_window", lambda: "Bloknot")
    monkeypatch.setattr("controlwin.tools.desktop.element_at", lambda x, y: "Saqlash")
    moved = []
    hooks = Hooks()
    hooks.make_room = lambda x, y: moved.append((x, y))
    executor = Executor(Settings(save_log=False, confirm_risky=False, dry_run=True), hooks, Screen(), FakeController())
    executor.mapper.frame = _frame()
    executor.mapper.mode = "norm"
    executor.elements_text()
    executor.run("click", {"element": 1, "intent": "Saqlash tugmasini bosaman"})
    assert moved == []


def test_look_asks_for_a_screenshot():
    executor = _executor()
    result = executor.run("look", {})
    assert result["status"] == "ok"
    assert executor.want_screenshot is True
