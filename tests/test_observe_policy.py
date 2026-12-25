"""Skrinshot faqat daraxt yetmasa yoki model so'rasa yuboriladi."""
from controlwin.observe import attach_screenshot


def test_screenshot_is_sent_when_the_tree_is_empty():
    assert attach_screenshot(has_controls=False, asked_look=False, zoomed=False, first=False) is True


def test_screenshot_is_skipped_when_numbered_controls_exist():
    assert attach_screenshot(has_controls=True, asked_look=False, zoomed=False, first=False) is False


def test_screenshot_is_sent_when_the_model_asks_to_look():
    assert attach_screenshot(has_controls=True, asked_look=True, zoomed=False, first=False) is True


def test_first_turn_always_includes_a_screenshot():
    assert attach_screenshot(has_controls=True, asked_look=False, zoomed=False, first=True) is True


def test_zoom_always_includes_a_screenshot():
    assert attach_screenshot(has_controls=True, asked_look=False, zoomed=True, first=False) is True


def test_offscreen_controls_do_not_count_as_a_usable_tree(monkeypatch):
    import numpy as np
    from PIL import Image
    from controlwin.config import Settings
    from controlwin.screen import Frame, Screen
    from controlwin.tools import Executor, Hooks

    monkeypatch.setattr("controlwin.tools.desktop.ui_elements",
                        lambda: [("tugma", "Saqlash", 5000, 30)])
    monkeypatch.setattr("controlwin.tools.desktop.browser_tabs", lambda: [])
    monkeypatch.setattr("controlwin.tools.observe.snapshot", lambda screen, tabs=None: "windows")
    executor = Executor(Settings(save_log=False), Hooks(), Screen(), type("C", (), {"stop": None})())
    executor.mapper.frame = Frame(Image.new("RGB", (1366, 768), "#223344"), 0, 0, 1920, 1080,
                                  np.zeros((108, 192), np.uint8))
    executor.mapper.mode = "norm"
    executor.elements_text()
    assert executor.visible == []
    assert attach_screenshot(has_controls=bool(executor.visible), asked_look=False, zoomed=False, first=False)
