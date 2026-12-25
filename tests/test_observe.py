import numpy as np
from PIL import Image

from controlwin.observe import desktop_report, monitor_index, pick_monitor
from controlwin.screen import Frame, Mapper, Screen
from controlwin.speech_local import command_after_wake, heard_wake, normalize_speech


MONITORS = [
    {"left": 0, "top": 0, "width": 1920, "height": 1080, "is_primary": True},
    {"left": 1920, "top": 0, "width": 1920, "height": 1080, "is_primary": False},
    {"left": -1280, "top": 0, "width": 1280, "height": 1024, "is_primary": False},
]


def test_pick_monitor_follows_the_point_on_any_screen():
    assert pick_monitor(MONITORS, 100, 100)["left"] == 0
    assert pick_monitor(MONITORS, 2000, 40)["left"] == 1920
    assert pick_monitor(MONITORS, -100, 10)["left"] == -1280
    assert pick_monitor(MONITORS, 9000, 10)["is_primary"] is True
    assert monitor_index(MONITORS, MONITORS[1]) == 2


def test_mapper_uses_second_monitor_origin():
    frame = Frame(Image.new("RGB", (1366, 768), "#223344"), 1920, 0, 1920, 1080, np.zeros((108, 192), np.uint8))
    mapper = Mapper("norm")
    mapper.frame = frame
    assert mapper.to_screen(0, 0) == (1920, 0)
    assert mapper.to_screen(500, 500) == (2880, 540)
    assert mapper.to_model(2880, 540) == (500, 500)


def test_desktop_report_lists_every_monitor_and_window():
    windows = [
        {"title": "Bloknot", "exe": "notepad.exe", "monitor": 2, "active": True},
        {"title": "Chrome", "exe": "chrome.exe", "monitor": 1, "active": False},
    ]
    text = desktop_report(MONITORS, windows, active_monitor=2)
    assert "3 monitors" in text
    assert "monitor 2" in text
    assert "Bloknot" in text and "notepad.exe" in text
    assert "Chrome" in text
    assert "active monitor: 2" in text


def test_microphone_guide_matches_windows_language():
    from controlwin.mic_guide import microphone_guide, ui_language
    uz, ru, en = microphone_guide("uz"), microphone_guide("ru"), microphone_guide("en")
    assert "Control Win" in uz and "ish stoli" in uz.casefold()
    assert "Control Win" in ru and "микрофон" in ru.casefold()
    assert "Control Win" in en and "desktop" in en.casefold()
    assert "nutq" in uz.casefold() and "речи" in ru.casefold() and "speech" in en.casefold()
    assert ui_language(0x0443) == "uz"
    assert ui_language(0x0419) == "ru"
    assert ui_language(0x0409) == "en"
    assert ui_language(0x041F) == "en"


def test_wake_name_gets_an_answer(monkeypatch):
    from controlwin.wake import WakeListen
    heard = []

    class Settings:
        wake_listen = True
        wake_name = "Yordamchi"

    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "Yordamchi bloknotni och")
    monkeypatch.setattr("controlwin.wake.speak", lambda text: heard.append(text))
    wake = WakeListen(Settings(), heard.append, lambda text: heard.append("cmd:" + text))
    wake._handle(b"\0\0")
    assert "Eshitaman" in heard[0]
    assert "cmd:bloknotni och" in heard


def test_wake_uses_backup_when_windows_speech_is_empty(monkeypatch):
    from controlwin.wake import WakeListen
    heard = []

    class Settings:
        wake_name = "Yordamchi"

    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "")
    monkeypatch.setattr("controlwin.wake.backup_transcribe", lambda settings, wav: "Yordamchi")
    monkeypatch.setattr("controlwin.wake.speak", lambda text: heard.append(text))
    wake = WakeListen(Settings(), heard.append, lambda text: heard.append("cmd:" + text))
    wake._handle(b"\0\0")
    assert "Eshitaman" in heard[0]
    assert any("Buyruq bering" in item for item in heard)


def test_empty_speech_is_shown(monkeypatch):
    from controlwin.wake import WakeListen
    heard = []

    class Settings:
        wake_name = "Yordamchi"

    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "")
    monkeypatch.setattr("controlwin.wake.backup_transcribe", lambda settings, wav: "")
    monkeypatch.setattr("controlwin.wake.recognizer_ready", lambda: True)
    wake = WakeListen(Settings(), heard.append, lambda text: heard.append("cmd"))
    wake._handle(b"\0\0")
    assert heard and "cmd" not in heard[0]
    assert "matn" in heard[0]


def test_missing_windows_speech_is_shown(monkeypatch):
    from controlwin.wake import WakeListen
    heard = []

    class Settings:
        wake_name = "Yordamchi"

    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "")
    monkeypatch.setattr("controlwin.wake.backup_transcribe", lambda settings, wav: "")
    monkeypatch.setattr("controlwin.wake.recognizer_ready", lambda: False)
    wake = WakeListen(Settings(), heard.append, lambda text: heard.append("cmd"))
    wake._handle(b"\0\0")
    assert heard and "nutq" in heard[0]


def test_speech_console_stays_hidden(monkeypatch):
    import subprocess
    import sys
    from controlwin.speech_local import transcribe_wav
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["flags"] = kwargs.get("creationflags", 0)

        class Done:
            stdout = ""
        return Done()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("controlwin.speech_local.recognizer_ready", lambda: True)
    monkeypatch.setattr("controlwin.speech_local._sapi_file", lambda path: "")
    monkeypatch.setattr(subprocess, "run", fake_run)
    transcribe_wav(b"RIFFxxxx")
    assert "Hidden" in captured["args"]
    assert captured["flags"] & 0x08000000


def test_wake_word_and_command_split():
    assert heard_wake("Yordamchi, bloknotni och", "Yordamchi")
    assert heard_wake("hey yordamchi", "Yordamchi")
    assert heard_wake("йордамчи", "Yordamchi")
    assert heard_wake("Ёрдамчи, блокнотни оч", "Yordamchi")
    assert not heard_wake("bloknotni och", "Yordamchi")
    assert command_after_wake("Yordamchi bloknotni och", "Yordamchi") == "bloknotni och"
    assert command_after_wake("йордамчи", "Yordamchi") == ""
    assert command_after_wake("йордамчи блокнотни оч", "Yordamchi") == "bloknotni och"
    assert command_after_wake("Yordamchi", "Yordamchi") == ""
    assert normalize_speech("  YoRdamchi! ") == "yordamchi"


def test_sleep_phrases_are_recognized():
    from controlwin.speech_local import heard_sleep
    assert heard_sleep("uxla")
    assert heard_sleep("pauza")
    assert heard_sleep("Yordamchi, uxla")
    assert heard_sleep("спи")
    assert heard_sleep("пауза")
    assert heard_sleep("sleep")
    assert not heard_sleep("bloknotni och")
    assert not heard_sleep("toxta")


def test_settings_language_follows_choice_and_windows():
    from controlwin.i18n import settings_lang, tr
    assert settings_lang("uz", 0x0419) == "uz"
    assert settings_lang("auto", 0x0419) == "ru"
    assert settings_lang("auto", 0x0443) == "uz"
    assert settings_lang("auto", 0x0409) == "en"
    assert tr("save", "ru") == "Сохранить"
    assert tr("save", "uz") == "Saqlash"
    assert tr("save", "en") == "Save"
    assert "Настройки" in tr("settings_title", "ru")


def test_asleep_ignores_work_until_wake_name(monkeypatch):
    from controlwin.wake import WakeListen
    heard, commands, woke = [], [], []

    class Settings:
        wake_name = "Yordamchi"

    asleep = {"on": True}
    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "bloknotni och")
    monkeypatch.setattr("controlwin.wake.speak", lambda text: None)
    wake = WakeListen(Settings(), heard.append, commands.append,
                      is_asleep=lambda: asleep["on"], on_wake=lambda: woke.append(True) or asleep.update(on=False))
    wake._handle(b"\0\0")
    assert commands == []
    assert woke == []
    assert heard and "uxlayapman" in heard[0].casefold()

    heard.clear()
    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "Yordamchi")
    wake._handle(b"\0\0")
    assert woke == [True]
    assert commands == []


def test_installer_asks_for_microphone():
    from pathlib import Path
    text = Path(__file__).resolve().parents[1].joinpath("exe/ornatuvchi.nsi").read_text(encoding="utf-8")
    assert "--mikrofon" in text
    assert "--fon" in text
    assert "ms-settings:privacy-microphone" not in text


def test_settings_window_has_minimize_and_language():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from controlwin.config import Settings
    from controlwin.settings_ui import SettingsDialog
    app = QApplication.instance() or QApplication([])
    dialog = SettingsDialog(Settings(ui_lang="ru"))
    flags = dialog.windowFlags()
    assert flags & Qt.WindowType.WindowMinimizeButtonHint
    assert dialog.ui_lang.currentData() == "ru"
    assert dialog.save_button.text() == "Сохранить"
    dialog.close()
    assert app is not None


def test_forced_sleep_closes_avatar_eyes():
    from controlwin.avatar import Avatar
    avatar = Avatar("bulut", "#2a7fff", seed=1)
    avatar.force_sleep = True
    for _ in range(20):
        avatar.step(0.05, (0.8, 0.0), 0.0, 0.0)
    assert avatar.asleep
    assert avatar.open.value < 0.2


def test_voice_print_matches_same_speaker_and_rejects_other():
    import numpy as np
    from controlwin.voice_id import embed, same_speaker
    t = np.arange(16000) / 16000
    owner = (np.sin(2 * np.pi * 180 * t) * 8000 + np.sin(2 * np.pi * 360 * t) * 2000).astype(np.int16).tobytes()
    other = (np.sin(2 * np.pi * 420 * t) * 8000 + np.sin(2 * np.pi * 840 * t) * 2000).astype(np.int16).tobytes()
    print_owner = embed(owner)
    assert same_speaker(print_owner, embed(owner))
    assert not same_speaker(print_owner, embed(other))


def test_camera_face_maps_to_look_direction():
    import numpy as np
    from controlwin.camera_gaze import face_look, find_face
    frame = np.zeros((120, 160), np.uint8)
    frame[30:80, 10:50] = 220
    box = find_face(frame)
    assert box is not None
    look_x, look_y = face_look(box, 160, 120)
    assert look_x < -0.2
    frame2 = np.zeros((120, 160), np.uint8)
    assert find_face(frame2) is None
    wide = np.zeros((120, 160), np.uint8)
    wide[0:90, 10:150] = 220
    assert find_face(wide) is None


def _tone(hz: float, seconds: float = 1.0) -> bytes:
    t = np.arange(int(16000 * seconds)) / 16000
    return (np.sin(2 * np.pi * hz * t) * 8000 + np.sin(2 * np.pi * hz * 2 * t) * 2000).astype(np.int16).tobytes()


def test_live_gate_keeps_owner_and_silences_other_speaker():
    from controlwin.voice_id import OwnerGate, embed
    owner, other = _tone(180), _tone(420)

    class Settings:
        voice_lock = True
        voice_prints = [embed(owner)]

    gate = OwnerGate(Settings())
    kept = b"".join(gate.feed(owner[i:i + 3200]) for i in range(0, len(owner), 3200))
    gate.reset()
    blocked = b"".join(gate.feed(other[i:i + 3200]) for i in range(0, len(other), 3200))
    assert kept[-3200:] == owner[-3200:]
    assert blocked[-3200:] == b"\0" * 3200


def test_live_gate_passes_audio_when_lock_is_off():
    from controlwin.voice_id import OwnerGate
    chunk = _tone(300, 0.1)

    class Settings:
        voice_lock = False
        voice_prints = [[1.0]]

    assert OwnerGate(Settings()).feed(chunk) == chunk


def test_wake_rejects_other_voice_when_owner_is_enrolled(monkeypatch):
    from controlwin.wake import WakeListen
    heard, commands = [], []

    class Settings:
        wake_name = "Yordamchi"
        voice_lock = True
        voice_prints = [[1.0, 0.0]]

    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "Yordamchi")
    monkeypatch.setattr("controlwin.wake.speak", lambda text: None)
    monkeypatch.setattr("controlwin.wake.owner_speaking", lambda settings, pcm: False)
    wake = WakeListen(Settings(), heard.append, commands.append)
    wake._handle(b"\0\0" * 100)
    assert commands == []
    assert heard and "ega" in heard[0].casefold()


def test_enroll_prompts_are_ready_to_read():
    from controlwin.voice_enroll import prompts
    for lang in ("uz", "ru", "en"):
        lines = prompts(lang)
        assert len(lines) == 3
        assert all(len(line.split()) >= 6 for line in lines)


def test_enroll_waits_until_phrase_is_fully_spoken():
    from controlwin.voice_enroll import PhraseCapture
    capture = PhraseCapture()
    silence = b"\0\0" * 1600
    speech = _tone(190, 0.1)
    for _ in range(8):
        capture.feed(silence)
        assert capture.utterance is None
        assert capture.progress < 100
    for _ in range(16):
        capture.feed(speech)
        assert capture.utterance is None
    for _ in range(10):
        capture.feed(silence)
    assert capture.utterance is not None
    assert capture.progress == 100
    assert len(capture.utterance) >= 16000 * 4


def test_enroll_rejects_too_short_phrase():
    from controlwin.voice_enroll import PhraseCapture
    capture = PhraseCapture()
    speech = _tone(190, 0.1)
    silence = b"\0\0" * 1600
    for _ in range(4):
        capture.feed(speech)
    for _ in range(10):
        capture.feed(silence)
    assert capture.utterance is None
    assert capture.too_short


def test_card_mic_click_toggles_without_crash():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from controlwin.config import Settings
    from controlwin.island import Island
    app = QApplication.instance() or QApplication([])
    island = Island(Settings())
    got = []
    island.mic_toggled.connect(got.append)
    island.expand()
    app.processEvents()
    island.mic.click()
    app.processEvents()
    island.mic.click()
    app.processEvents()
    assert got == [True, False]
    island.close()
    assert app is not None


def test_awake_owner_command_runs_without_saying_the_name(monkeypatch):
    from controlwin.wake import WakeListen
    heard, commands = [], []

    class Settings:
        wake_listen = True
        wake_name = "Yordamchi"

    monkeypatch.setattr("controlwin.wake.transcribe_wav", lambda wav: "bloknotni och")
    monkeypatch.setattr("controlwin.wake.speak", lambda text: None)
    monkeypatch.setattr("controlwin.wake.owner_speaking", lambda settings, pcm: True)
    wake = WakeListen(Settings(), heard.append, commands.append)
    wake._handle(b"\0\0")
    assert commands == ["bloknotni och"]
    assert heard == ["bloknotni och"]


def test_second_live_command_waits_until_the_first_task_finishes():
    import time
    from fakes import FakeLive
    from controlwin.config import Settings
    from controlwin.session import Events, Session

    class Rec(Events):
        def __init__(self):
            self.states, self.messages, self.errors = [], [], []
        def state(self, name): self.states.append(name)
        def status(self, text): pass
        def message(self, text, partial=False): self.messages.append(text)
        def heard(self, text): pass
        def error(self, text): self.errors.append(text)
        def usage(self, tokens): pass
        def mic(self, on): pass
        def closed(self): pass
        def annotate(self, item): pass
        def clear(self): pass
        def style(self, values): pass
        def clicked(self): pass
        def make_room(self, x, y): pass
        def confirm(self, text, x=None, y=None): return True

    server = FakeLive([
        [("wait", {"seconds": 0.6}), ("wait", {"seconds": 0.6})],
        [("wait", {"seconds": 0.2})],
    ])
    settings = Settings(provider="gemini_live", keys={"gemini": "k"},
                        base_urls={"gemini_live": server.url}, fallback=False)
    record = Rec()
    session = Session(settings, record, record)
    session.start()
    session.send_text("birinchi katta vazifa")
    time.sleep(0.2)
    session.send_text("ikkinchi katta vazifa")
    end = time.monotonic() + 12
    while time.monotonic() < end and len(server.texts) < 1:
        time.sleep(0.03)
    time.sleep(0.25)
    first_only = len(server.texts) == 1 and "birinchi" in server.texts[0]
    end = time.monotonic() + 12
    while time.monotonic() < end and len(server.texts) < 2:
        time.sleep(0.03)
    session.stop()
    session.join(5)
    server.close()
    assert first_only
    assert len(server.texts) == 2
    assert "ikkinchi" in server.texts[1]
    assert not record.errors
    assert session.alive is False


def test_queued_live_command_still_runs_after_mouse_takeover():
    """Birinchi vazifa sichqoncha aralashuvi bilan to'xtasa ham, navbatdagi buyruq yo'qolmaydi."""
    import time
    from fakes import FakeLive
    from controlwin.config import Settings
    from controlwin.session import Events, Session

    class Rec(Events):
        def __init__(self):
            self.errors = []
        def state(self, name): pass
        def status(self, text): pass
        def message(self, text, partial=False): pass
        def heard(self, text): pass
        def error(self, text): self.errors.append(text)
        def usage(self, tokens): pass
        def mic(self, on): pass
        def closed(self): pass
        def annotate(self, item): pass
        def clear(self): pass
        def style(self, values): pass
        def clicked(self): pass
        def make_room(self, x, y): pass
        def confirm(self, text, x=None, y=None): return True

    server = FakeLive([
        [("wait", {"seconds": 1.2})],
        [("wait", {"seconds": 0.2})],
    ])
    settings = Settings(provider="gemini_live", keys={"gemini": "k"},
                        base_urls={"gemini_live": server.url}, fallback=False)
    record = Rec()
    session = Session(settings, record, record)
    session.start()
    session.send_text("birinchi katta vazifa")
    session.send_text("ikkinchi katta vazifa")
    end = time.monotonic() + 6
    while time.monotonic() < end and len(server.texts) < 2:
        session.controller.takeover.set()
        time.sleep(0.03)
    session.stop()
    session.join(5)
    server.close()
    assert len(server.texts) == 2
    assert "ikkinchi" in server.texts[1]
    assert not record.errors


def test_screen_follows_active_monitor(monkeypatch):
    screen = Screen()
    monkeypatch.setattr(screen, "all_monitors", lambda: MONITORS)
    monkeypatch.setattr("controlwin.screen.foreground_center", lambda: (2100, 100))
    chosen = screen.follow_active()
    assert chosen["left"] == 1920
    assert screen.monitor()["left"] == 1920
