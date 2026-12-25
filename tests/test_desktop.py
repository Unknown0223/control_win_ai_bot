"""Haqiqiy ekranda to'liq sinov. Sichqonchani o'zi boshqaradi, shuning uchun faqat CONTROLWIN_DESKTOP_TEST=1 bilan."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

if not os.environ.get("CONTROLWIN_DESKTOP_TEST"):
    pytest.skip("CONTROLWIN_DESKTOP_TEST=1 kerak", allow_module_level=True)

from fakes import FakeHTTP, FakeLive, image_count
from pynput import mouse

from controlwin import desktop
from controlwin.config import Settings, data_dir
from controlwin.screen import Screen
from controlwin.session import Events, Session
from controlwin.tools import Hooks

HERE = Path(__file__).parent
PYTHON = os.environ.get("CONTROLWIN_TEST_PYTHON", sys.executable)      # masalan Wine ichidagi Windows Python
MON = Screen().monitor()


def at(x, y):
    """Oyna ichidagi nuqta -> model koordinatasi (0-1000)."""
    return {"x": (ORIGIN[0] + x + 0.5) / MON["width"] * 1000, "y": (ORIGIN[1] + y + 0.5) / MON["height"] * 1000}


ORIGIN = (0, 0)
LINE, BUTTON, BOX, TEXT = (200, 50), (560, 50), (480, 115), (200, 190)


def until(check, timeout=12.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            value = check()
        except (ValueError, OSError):
            value = None
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError("kutilgan holat kelmadi")


class Target:
    def __init__(self, tmp_path, title="Nishon"):
        global ORIGIN
        self.file = tmp_path / "holat.json"
        self.process = subprocess.Popen([PYTHON, str(HERE / "target_app.py"), str(self.file), title])
        until(lambda: self.file.exists() and desktop.active_window().startswith(title), 40)
        time.sleep(0.3)
        ORIGIN = tuple(until(self)["origin"])

    def __call__(self) -> dict:
        for _ in range(50):         # nishon ayni paytda yozayotgan bo'lishi mumkin
            try:
                return json.loads(self.file.read_text("utf-8"))
            except (ValueError, OSError):
                time.sleep(0.02)
        raise AssertionError("nishon holati o'qilmadi")

    def close(self):
        self.process.kill()
        self.process.wait()


class Record(Events, Hooks):
    def __init__(self, answer=True):
        self.states, self.messages, self.errors, self.questions, self.drawn = [], [], [], [], []
        self.answer, self.over = answer, threading.Event()

    def state(self, name): self.states.append(name)
    def message(self, text, partial=False): self.messages.append(text)
    def error(self, text): self.errors.append(text)
    def annotate(self, item): self.drawn.append(item)
    def closed(self): self.over.set()

    def confirm(self, text, x=None, y=None):
        self.questions.append(text)
        return self.answer


@pytest.fixture
def target(tmp_path):
    t = Target(tmp_path)
    yield t
    t.close()


@pytest.fixture
def make(request):
    opened = []

    def build(mode, scripts, answer=True, speed="tez", **options):
        if mode == "live":
            server = FakeLive(scripts, **options)
            settings = Settings(provider="gemini_live", keys={"gemini": "k"}, base_urls={"gemini_live": server.url},
                                speed=speed, fallback=False)
        else:
            server = FakeHTTP(scripts)
            settings = Settings(provider=mode, keys={Settings.key_group(mode): "k"}, base_urls={mode: server.url},
                                speed=speed)
        record = Record(answer)
        session = Session(settings, record, record)
        session.start()
        opened.append((session, server))
        return session, server, record
    yield build
    for session, server in opened:
        session.stop()
        session.join(5)
        server.close()
        assert not session.alive


def full_script():
    return [
        [("click", dict(at(*LINE), intent="Maydonni bosaman")),
         ("type_text", {"text": "Salom, oʻzbekcha gʻoya! Привет 123", "intent": "Matn yozaman"})],
        ("click", dict(at(*BOX), intent="Belgilayman")),
        ("scroll", dict(at(*TEXT), direction="down", amount=5)),
        ("drag", dict(at(36, 350), x2=at(300, 350)["x"], y2=at(300, 350)["y"], intent="Suraman")),
        ("click", dict(at(*BUTTON), intent="Xabarni yuborish", risky=True)),
        ("annotate", dict(at(*BUTTON), shape="circle", text="Mana shu")),
    ]


@pytest.mark.parametrize("mode", ["live", "gemini_lite", "openrouter"])
def test_whole_task(mode, target, make):
    script = full_script()
    session, server, record = make(mode, [script] if mode == "live" else
                                   [s if isinstance(s, list) else [s] for s in script])
    session.send_text("Formani to'ldir")
    until(lambda: record.messages and "Bajardim." in record.messages, 40)
    state = until(lambda: target()["clicks"] == 1 and target())
    assert state["line"] == "Salom, oʻzbekcha gʻoya! Привет 123"
    assert state["box"] is True and state["scroll"] > 5 and state["slider"] > 40
    assert len(record.questions) == 1 and "yuborish" in record.questions[0]
    assert record.drawn[0]["shape"] == "circle" and not record.errors
    log = (data_dir() / "amallar.jsonl").read_text("utf-8")
    assert "Salom, o" not in log and "text_length" in log
    if mode == "live":
        assert [r[1]["status"] for r in server.results] == ["ok"] * 7
        assert server.results[-1][1]["user_request"] == "Formani to'ldir"
        # Har bir javobdan oldin yangi kadr ketadi: AI eski ekranga qarab ishlamaydi.
        kinds = ["video" if "video" in m.get("realtimeInput", {}) else next(iter(m)) for m in server.sent]
        assert all(kinds[i - 1] == "video" for i, k in enumerate(kinds) if k == "toolResponse")
    until(lambda: record.states[-1] == "listening")


def test_denied(target, make):
    session, server, record = make("live", [[("click", dict(at(*BUTTON), intent="Xabarni yuborish"))]], answer=False)
    session.send_text("yubor")
    until(lambda: server.results)
    assert server.results[0][1]["status"] == "denied"
    time.sleep(0.3)
    assert target()["clicks"] == 0


def test_blocked(target, make):
    session, server, record = make("live", [[("click", dict(at(*LINE), intent="bosaman")),
                                             ("type_text", {"text": "rm -rf ~", "intent": "tozalayman"})]])
    session.send_text("x")
    until(lambda: len(server.results) == 2)
    assert server.results[1][1]["status"] == "blocked" and target()["line"] == "" and not record.questions


def test_mouse_takeover_and_resume(target, make):
    session, server, record = make("live", [[("click", dict(at(*BOX), intent="Belgilayman")),
                                             ("click", dict(at(*BUTTON), intent="Tugma"))]], speed="sekin")
    pointer = mouse.Controller()
    pointer.position = (20, 780)
    session.send_text("bos")
    until(lambda: session.controller.acting)
    time.sleep(0.15)
    pointer.position = (1000, 700)          # foydalanuvchi sichqonchani oldi
    until(lambda: record.states[-1] == "paused")
    assert target()["box"] is False and not server.results      # javob ham ketmagan: AI kutib turibdi
    time.sleep(1.0)
    assert pointer.position == (1000, 700)
    session.resume()
    until(lambda: target()["clicks"] == 1)
    assert server.results[0][1]["status"] == "interrupted"


def test_stop_is_immediate(target, make):
    session, server, record = make("live", [[("type_text", {"text": "a" * 3000, "intent": "yozaman"})]], speed="sekin")
    pointer = mouse.Controller()
    pointer.position = (ORIGIN[0] + LINE[0], ORIGIN[1] + LINE[1])
    pointer.click(mouse.Button.left)
    session.send_text("yoz")
    until(lambda: len(target()["line"]) > 5)
    started = time.monotonic()
    session.stop()
    assert record.over.wait(3) and time.monotonic() - started < 1.0
    length = len(target()["line"])
    time.sleep(0.4)
    assert abs(len(target()["line"]) - length) <= 2 and length < 200


def test_connection_drop_resumes(target, make):
    session, server, record = make("live", [
        [("click", dict(at(*BOX), intent="Belgilayman")), "drop"],
        [("click", dict(at(*BUTTON), intent="Tugma"))]])
    session.send_text("Ikkalasini bos")
    until(lambda: target()["clicks"] == 1, 20)
    assert server.connections == 2 and target()["box"] is True
    assert server.setups[1]["setup"]["sessionResumption"] == {"handle": "handle-1"}
    assert "Ikkalasini bos" in server.texts[1]


def test_simplified_setup(target, make):
    session, server, record = make("live", [[("click", dict(at(*BOX), intent="Belgilayman"))]],
                                   reject={1: (1007, "Request contains an invalid argument.")})
    session.send_text("bos")
    until(lambda: target()["box"])
    assert "mediaResolution" not in server.setups[1]["setup"]["generationConfig"] and not record.errors


def test_fallback_on_quota(target):
    live = FakeLive([], reject={1: (1011, "You exceeded your current quota")})
    http = FakeHTTP([[("click", dict(at(*BOX), intent="Belgilayman"))], [("done", {"summary": "Tayyor"})]])
    settings = Settings(keys={"gemini": "k"}, base_urls={"gemini_live": live.url, "gemini_lite": http.url}, speed="tez")
    record = Record()
    session = Session(settings, record, record)
    session.start()
    session.send_text("belgila")
    until(lambda: "Tayyor" in record.messages)
    assert target()["box"] is True and "zaxira" in record.errors[0]
    assert "belgila" in json.dumps(http.requests[0][2], ensure_ascii=False)
    session.stop()
    session.join()


def test_new_instruction_while_working(target, make):
    session, server, record = make("gemini_lite", [
        [("wait", {"seconds": 1})], [("click", dict(at(*BOX), intent="Belgilayman"))], [("done", {"summary": "Tayyor"})]])
    session.send_text("birinchi")
    until(lambda: len(server.requests) == 1)
    time.sleep(0.3)
    session.send_text("ikkinchi")
    until(lambda: "Tayyor" in record.messages)
    assert "New instruction from the user: ikkinchi" in json.dumps(server.requests[1][2], ensure_ascii=False)
    assert image_count(server.requests[-1][2]) == 2


def test_zoom_click(target, make):
    """Kattalashtirilgan rasmdagi koordinata bo'yicha kichik katakchani bosish."""
    px, py = ORIGIN[0] + BOX[0], ORIGIN[1] + BOX[1]
    width, height = MON["width"] // 4, MON["height"] // 4
    left, top = px - width // 2, py - height // 2
    session, server, record = make("live", [[
        ("zoom", at(*BOX)),
        ("click", {"x": (px + .5 - left) / width * 1000, "y": (py + .5 - top) / height * 1000, "in_zoom": True,
                   "intent": "Belgilayman"})]])
    session.send_text("bos")
    until(lambda: target()["box"])


def test_bad_arguments_do_not_crash(target, make):
    session, server, record = make("live", [[
        ("click", {"intent": "x"}), ("click", {"x": "abc", "y": 5, "intent": "x"}), ("click", {"x": 5000, "y": 5, "intent": "x"}),
        ("press_keys", {"keys": "hyper+q", "intent": "x"}), ("nima_bu", {}), ("scroll", dict(at(*TEXT), direction="yon")),
        ("press_keys", {"keys": "", "intent": "x"}), ("open_app", {"name": "../yoq;dastur", "intent": "och"})]])
    session.send_text("x")
    until(lambda: len(server.results) == 8 and "Bajardim." in record.messages, 30)
    assert {r[1]["status"] for r in server.results} == {"error"} and not record.errors


def test_slow_hand_is_noticed(target):
    """Odam sichqonchani sekin sursa ham agent joy beradi."""
    from controlwin.control import Controller, UserTakeover
    agent, person = Controller("sekin"), mouse.Controller()
    person.position = (100, 700)
    agent.begin()
    going = threading.Event()

    def nudge():
        while not going.wait(0.012):
            person.move(3, 0)
    hand = threading.Thread(target=nudge)
    hand.start()
    try:
        with pytest.raises(UserTakeover):
            agent.move(1100, 100)
    finally:
        going.set()
        hand.join()
    agent.begin()
    agent.move(300, 300)            # hech kim tegmasa oxirigacha boradi
    assert agent._pos() == (300, 300)


class FakeMic:
    def __init__(self, on_chunk):
        self.on_chunk = on_chunk
        FakeMic.last = self
        self.running = False

    def start(self): self.running = True
    def stop(self): self.running = False


def tone(blocks, level):
    import numpy as np
    return [(np.sin(np.arange(1600) / 8) * level).astype(np.int16).tobytes()] * blocks


def test_live_microphone(target, make, monkeypatch):
    monkeypatch.setattr("controlwin.session.Microphone", FakeMic)
    session, server, record = make("live", [])
    session.set_mic(True)
    until(lambda: FakeMic.last.running)
    for chunk in tone(5, 5000):
        FakeMic.last.on_chunk(chunk)
    until(lambda: len(server.audio) == 5 * 3200)        # ovoz uzluksiz va yo'qotishsiz ketdi
    session.set_mic(False)
    until(lambda: any("audioStreamEnd" in m.get("realtimeInput", {}) for m in server.sent))
    assert not FakeMic.last.running and any("video" in m.get("realtimeInput", {}) for m in server.sent)


def test_step_microphone(target, make, monkeypatch):
    """Bosqichli rejimda: gap ajratiladi, matnga aylantiriladi va buyruq sifatida bajariladi."""
    monkeypatch.setattr("controlwin.session.Microphone", FakeMic)
    monkeypatch.setattr("controlwin.speech_local.transcribe_wav", lambda wav: "")
    session, server, record = make("gemini_lite", [
        "katakchani belgila", [("click", dict(at(*BOX), intent="Belgilayman"))], [("done", {"summary": "Tayyor"})]])
    session.set_mic(True)
    until(lambda: FakeMic.last.running)
    for chunk in tone(3, 30) + tone(10, 6000) + tone(12, 30):
        FakeMic.last.on_chunk(chunk)
    until(lambda: "Tayyor" in record.messages)
    assert target()["box"] is True
    assert "gemini-transcribe-1" in server.requests[0][0] and "katakchani belgila" in json.dumps(server.requests[1][2])


def test_no_audio_device(target, make):
    """Mikrofon yo'q kompyuterda dastur yiqilmaydi, tushunarli xabar chiqadi."""
    session, server, record = make("live", [[("click", dict(at(*BOX), intent="Belgilayman"))]])
    session.set_mic(True)
    until(lambda: record.errors)
    assert "ikrofon" in record.errors[0] or "Ovoz" in record.errors[0]
    session.send_text("belgila")
    until(lambda: target()["box"])


def test_silent_ai_does_not_hang(target, make, monkeypatch):
    monkeypatch.setattr("controlwin.engine_live.REPLY_LIMIT", 2)
    session, server, record = make("live", [], mute=True)
    session.send_text("x")
    until(lambda: record.errors)
    assert "javob bermayapti" in record.errors[0] and session.alive
