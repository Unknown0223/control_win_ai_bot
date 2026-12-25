import os
from pathlib import Path

import pytest

from controlwin.config import Settings
from controlwin.wake import should_listen_wake


def test_default_browser_is_the_windows_default():
    from controlwin.desktop import default_browser_exe
    path = default_browser_exe()
    assert path
    assert Path(path).exists()
    assert Path(path).name.lower().endswith(".exe")


def test_open_url_starts_the_default_browser_when_none_is_open(monkeypatch):
    from controlwin import desktop

    started = []
    monkeypatch.setattr(desktop, "browser_hwnd", lambda: 0)
    monkeypatch.setattr(desktop, "default_browser_exe", lambda: r"C:\Default\browser.exe")
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda args, **kwargs: started.append(args))
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: started.append(["webbrowser", url]))
    desktop.open_url("youtube.com", controller=object())
    assert started and started[0][0] == r"C:\Default\browser.exe"
    assert started[0][-1] == "https://youtube.com"


def test_telegram_opens_without_start_menu_search(monkeypatch):
    from controlwin import desktop

    keys, launched = [], []

    class FakeController:
        def hotkey(self, keys_): keys.append(keys_)
        def sleep(self, _seconds): pass
        def type_text(self, text): keys.append(text)

    monkeypatch.setattr(desktop, "focus_app", lambda name: False)
    monkeypatch.setattr(desktop, "launch_app", lambda name: launched.append(name) or True)
    desktop.open_app("Telegram", FakeController())
    assert "win" not in keys
    assert launched == ["Telegram"]


def test_telegram_is_found_when_installed():
    from controlwin.desktop import find_app
    found = find_app("Telegram")
    if os.name != "nt":
        pytest.skip("Windows")
    # Store yoki Desktop: yo'l yoki AppID. Topilmasa o'rnatilmagan.
    if not found:
        pytest.skip("Telegram o'rnatilmagan")
    assert "telegram" in found.casefold()


def test_hidden_island_still_listens_for_the_wake_name():
    assert should_listen_wake(
        wake_listen=True, asleep=False, hidden=True,
        session_alive=False, mic_on=False, working=False,
    ) is True


def test_island_follows_the_active_window_monitor_and_starts_hidden():
    """Qaysi monitorda oyna ishlayotgan bo'lsa, orol o'sha monitorga o'tadi."""
    settings = Settings()
    assert settings.follow_monitor is True
    assert settings.start_hidden is True


def test_saved_config_follows_the_window_monitor(tmp_path, monkeypatch):
    """Eski sozlamada o'chiq qolgan kuzatuv yana yoqiladi: orol ish monitoriga qaytadi."""
    import json
    from controlwin.config import data_dir
    path = data_dir() / "config.json"
    path.write_text(json.dumps({"follow_monitor": False, "start_hidden": True}), "utf-8")
    loaded = Settings.load()
    assert loaded.follow_monitor is True
    assert loaded.start_hidden is True
