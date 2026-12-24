import os
from pathlib import Path

from controlwin import guard
from controlwin.observe import desktop_report


MONITORS = [
    {"left": 0, "top": 0, "width": 1920, "height": 1080, "is_primary": True},
]


def test_youtube_volume_click_on_windows_speaker_is_blocked():
    verdict = guard.check(
        "click",
        {"intent": "ovoz balandligini o'rtacha darajaga sozlash",
         "target": "Том Динамики (USB Audio Device): 100%"},
        "(809) YouTube – Yandex Brauzer [browser.exe]",
        request="youtube sahifalar ovozini ortacha qilibber",
    )
    assert verdict.level == guard.BLOCK
    assert "brauzer" in verdict.reason.casefold() or "youtube" in verdict.reason.casefold()


def test_windows_volume_request_still_allows_speaker_click():
    verdict = guard.check(
        "click",
        {"intent": "Windows ovozini o'rtacha qil",
         "target": "Speakers: 80%"},
        " [explorer.exe]",
        request="windows ovozini ortacha qil",
    )
    assert verdict.level == guard.ALLOW


def test_youtube_tab_close_on_control_win_window_is_blocked():
    verdict = guard.check(
        "click",
        {"intent": "Uchinchi YouTube tabini yopish", "target": "Control Win"},
        "Control Win [Control Win.exe]",
        request="yandex browserda youtube sahifalarni faqat bittasini qoldir",
    )
    assert verdict.level == guard.BLOCK


def test_memory_keeps_user_and_assistant_turns(tmp_path, monkeypatch):
    from controlwin.memory import recent_text, remember
    monkeypatch.setenv("CONTROLWIN_HOME", str(tmp_path))
    remember("user", "youtube oynalarini bittasini qoldir")
    remember("assistant", "Brauzerdagi ortiqcha sahifalarni yopaman.")
    text = recent_text()
    assert "youtube oynalarini bittasini qoldir" in text
    assert "Brauzerdagi ortiqcha sahifalarni yopaman." in text
    saved = Path(tmp_path, "suhbat.jsonl").read_text(encoding="utf-8")
    assert "youtube oynalarini bittasini qoldir" in saved


def test_wake_pauses_while_the_session_is_working():
    from controlwin.wake import should_listen_wake
    assert should_listen_wake(
        wake_listen=True, asleep=False, hidden=False,
        session_alive=True, mic_on=False, working=True,
    ) is False
    assert should_listen_wake(
        wake_listen=True, asleep=False, hidden=False,
        session_alive=True, mic_on=False, working=False,
    ) is True


def test_desktop_report_lists_browser_tabs():
    windows = [{"title": "YouTube – Yandex Brauzer", "exe": "browser.exe", "monitor": 1, "active": True}]
    tabs = ["YouTube", "Hamdam Sobirov - YouTube", "Sales"]
    text = desktop_report(MONITORS, windows, active_monitor=1, tabs=tabs)
    assert "YouTube" in text
    assert "Hamdam Sobirov - YouTube" in text
    assert "Sales" in text
    assert "tab" in text.casefold()


def test_action_request_without_tools_needs_continue():
    from controlwin.engine_live import needs_continue
    assert needs_continue("youtube sahifalarni yop va ovozini ortacha qil", acted=False) is True
    assert needs_continue("youtube sahifalarni yop va ovozini ortacha qil", acted=True) is False
    assert needs_continue("salom", acted=False) is False


def test_youtube_player_volume_named_громкость_is_allowed():
    verdict = guard.check(
        "click",
        {"intent": "YouTube pleyer ovozini o'rtacha qil", "target": "Громкость"},
        "(809) YouTube – Yandex Brauzer [browser.exe]",
        request="youtube ovozini ortacha qil",
    )
    assert verdict.level == guard.ALLOW


def test_youtube_volume_keys_do_not_change_windows_volume():
    verdict = guard.check(
        "press_keys",
        {"keys": "volume_down", "intent": "ovozini pasaytir"},
        "(809) YouTube – Yandex Brauzer [browser.exe]",
        request="youtube ovozini ortacha qil",
    )
    assert verdict.level == guard.BLOCK


def test_memory_hides_api_keys(tmp_path, monkeypatch):
    from controlwin.memory import recent_text, remember
    monkeypatch.setenv("CONTROLWIN_HOME", str(tmp_path))
    remember("user", "kalit AIzaSyDummyKeyValue1234567890abcd")
    text = recent_text()
    assert "AIzaSyDummyKeyValue1234567890abcd" not in text
    assert "kalit" in text


def test_queued_command_resumes_after_takeover():
    import asyncio
    from controlwin.config import Settings
    from controlwin.session import Events, Session

    class Rec(Events):
        def state(self, name): pass
        def status(self, text): pass
        def message(self, text, partial=False): pass
        def heard(self, text): pass
        def error(self, text): pass
        def usage(self, tokens): pass
        def mic(self, on): pass
        def closed(self): pass

    session = Session(Settings(), Rec(), Rec())
    session.inbox.put_nowait(("text", "ikkinchi katta vazifa"))
    session._resume.set()

    async def run():
        await asyncio.wait_for(session.wait_for_user(), 0.4)

    asyncio.run(run())
    assert session.paused is False


def test_wake_pauses_while_the_assistant_is_speaking():
    from controlwin.wake import should_listen_wake
    assert should_listen_wake(
        wake_listen=True, asleep=False, hidden=False,
        session_alive=True, mic_on=False, working=False, speaking=True,
    ) is False
