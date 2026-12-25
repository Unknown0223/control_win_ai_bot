"""Butun dastur: panel, global tugmalar, tasdiqlash oynasi. CONTROLWIN_DESKTOP_TEST=1 bilan ishlaydi."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

if not os.environ.get("CONTROLWIN_DESKTOP_TEST"):
    pytest.skip("CONTROLWIN_DESKTOP_TEST=1 kerak", allow_module_level=True)

import test_desktop as base
from fakes import FakeLive
from controlwin import desktop
from controlwin.control import Controller
from test_desktop import BOX, BUTTON, LINE, at, until

SHOTS = os.environ.get("CONTROLWIN_SHOTS")


@pytest.fixture
def app(tmp_path):
    started = []

    def run(scripts, speed="ortacha", **settings):
        target = base.Target(tmp_path)
        server = FakeLive(scripts(target) if callable(scripts) else scripts)
        home = tmp_path / "home"
        home.mkdir()
        (home / "config.json").write_text(json.dumps(dict(
            {"keys": {"gemini": "k"}, "base_urls": {"gemini_live": server.url}, "speed": speed}, **settings)))
        log = (tmp_path / "dastur.log").open("w")
        process = subprocess.Popen([base.PYTHON, "-m", "controlwin"], cwd=Path(__file__).parent.parent,
                                   env=dict(os.environ, CONTROLWIN_HOME=str(home)), stdout=log, stderr=log)
        started.extend([target, server, process])
        until(panel_ready, 40)
        time.sleep(0.6)
        focus_panel()
        return target, server, process, home
    yield run
    target, server, process = started
    process.terminate()
    process.wait(10)
    target.close()
    server.close()
    text = (tmp_path / "dastur.log").read_text()
    assert "Traceback" not in text and "Error" not in text, text


def panel_ready() -> bool:
    if base.PYTHON == sys.executable:
        return desktop.active_window() == "Control Win"
    # Wine panelni oyna boshqaruvchisidan yashiradi: ko'ringanining o'zi yetarli.
    return bool(subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "Control Win"],
                               capture_output=True, text=True).stdout.strip())


def focus_panel() -> None:
    if base.PYTHON != sys.executable:       # Wine'da fokus faqat bosish bilan o'tadi
        time.sleep(2)
        subprocess.run(["xdotool", "mousemove", "640", "12", "click", "1"])     # yig'ilgan bo'lsa ochiladi
        time.sleep(1.2)
        subprocess.run(["xdotool", "mousemove", "560", "80", "click", "1"])
        time.sleep(0.4)


def island() -> tuple[int, int, int]:
    """Orol oynasining chap, tepa nuqtasi va balandligi."""
    from Xlib.display import Display
    d = Display()
    for window in subprocess.run(["xdotool", "search", "--name", "^Control Win$"], capture_output=True,
                                 text=True).stdout.split():
        w = d.create_resource_object("window", int(window))
        g = w.get_geometry()
        if g.width == 560:
            p = w.translate_coords(d.screen().root, 0, 0)
            return -p.x, -p.y, g.height
    raise AssertionError("orol topilmadi")


def shot(name):
    if SHOTS:
        base.Screen().grab().image.save(f"{SHOTS}/{name}.png")


def person():
    """Odamning o'zi: panelga yozadi va tugma bosadi (alohida jarayonsiz, tizim orqali)."""
    return Controller("tez")


def panel_text(person, text):
    person.type_text(text)
    person.hotkey("enter")


def test_type_confirm_and_finish(app):
    target, server, process, home = app(lambda t: [[
        [("click", dict(at(*LINE), intent="Maydonni bosaman")),
         ("type_text", {"text": "Salom, oʻzim!", "intent": "Matn yozaman"})],
        ("annotate", dict(at(*BOX), shape="circle", text="Mana shu katakcha", seconds=6)),
        ("annotate", dict(at(560, 200), shape="arrow", text="Strelka", seconds=6)),
        ("click", dict(at(*BUTTON), intent="Xabarni yuborish tugmasini bosaman", risky=True))]])
    me = person()
    shot("1-panel")
    panel_text(me, "Formani to'ldirib yubor")
    until(lambda: target()["line"] == "Salom, oʻzim!")
    assert server.texts[0] == "Formani to'ldirib yubor"
    time.sleep(2.0)             # karta ochiladi, tugmalar 0.6 soniyadan keyin bosiladigan bo'ladi
    shot("2-tasdiq")
    assert target()["clicks"] == 0
    left, top, height = island()
    me.click(left + 441, top + height - 106)        # "Ha, bajar"
    for _ in range(30):         # qo'l bosgandan keyin ham biroz siljiydi: bu aralashuv emas
        subprocess.run(["xdotool", "mousemove_relative", "--", "-3", "5"])
        time.sleep(0.03)
    until(lambda: target()["clicks"] == 1)
    time.sleep(0.6)
    shot("3-tugadi")
    assert [r[1]["status"] for r in server.results] == ["ok"] * 5
    assert process.poll() is None


def test_escape_twice_stops(app):
    target, server, process, home = app(lambda t: [[
        ("click", dict(at(*LINE), intent="bosaman")),
        ("type_text", {"text": "b" * 3000, "intent": "yozaman"})]], speed="sekin")
    me = person()
    panel_text(me, "yoz")
    until(lambda: len(target()["line"]) > 5)
    subprocess.run(["xdotool", "key", "Escape"])
    time.sleep(0.1)
    subprocess.run(["xdotool", "key", "Escape"])
    time.sleep(0.6)
    length = len(target()["line"])
    time.sleep(0.6)
    assert len(target()["line"]) == length < 400
    assert process.poll() is None


def test_panel_moves_away(app):
    """Nishon panel ostida bo'lsa, panel suriladi va bosish ilovaga tegadi."""
    target, server, process, home = app([])
    subprocess.run(["xdotool", "search", "--name", "^Nishon$", "windowmove", "440", "0"])
    time.sleep(0.5)
    base.ORIGIN = tuple(target()["origin"])
    server.scripts.append([("click", dict(at(*LINE), intent="bosaman")),
                           ("type_text", {"text": "tagidan", "intent": "yozaman"})])
    shot("4-panel-ustida")
    panel_text(person(), "yoz")
    until(lambda: target()["line"] == "tagidan")
    shot("5-panel-surildi")


@pytest.mark.skipif(base.PYTHON != sys.executable, reason="Wine shaffof joydan bosishni o'tkazmaydi")
def test_click_beside_island(app):
    """Yig'ilgan orolning ikki yonidagi shaffof joyga bosilsa, bosish pastdagi ilovaga tegadi."""
    target, server, process, home = app([])
    subprocess.run(["xdotool", "search", "--name", "^Nishon$", "windowmove", "240", "0"])
    me = person()
    me.click(1000, 700)         # tashqariga bosildi: orol yig'iladi
    time.sleep(1.5)
    x, y = target()["origin"]
    left, top, height = island()
    spot = (x + 480, y + 35)    # "Yuborish" tugmasining chap cheti
    shot("7-yonidan")
    assert left < spot[0] < left + 560 and top <= spot[1] < top + height, (left, top, height, spot)
    me.click(*spot)
    until(lambda: target()["clicks"] == 1)


@pytest.mark.skipif(base.PYTHON != sys.executable, reason="Wine tashqi kursor harakatini kechikib ko'radi")
def test_global_hotkey_and_takeover(app):
    """Ctrl+Shift+Space panelni chaqiradi; sichqoncha qimirlasa pauza, "Davom etish" bilan davom etadi."""
    target, server, process, home = app(lambda t: [[
        ("click", dict(at(*BOX), intent="Katakchani belgilayman")),
        ("click", dict(at(*BUTTON), intent="Tugmani bosaman"))]], speed="sekin")
    me = person()
    subprocess.run(["xdotool", "mousemove", "20", "780"])
    subprocess.run(["xdotool", "key", "ctrl+shift+space"])          # yashirinadi
    until(lambda: not panel_ready())
    subprocess.run(["xdotool", "key", "ctrl+shift+space"])          # qaytadi
    until(panel_ready)
    time.sleep(0.4)
    focus_panel()
    start = me._pos()
    panel_text(me, "ikkalasini bos")
    until(lambda: me._pos() != start)
    time.sleep(0.2)
    subprocess.run(["xdotool", "mousemove", "1000", "700"])
    time.sleep(1.5)
    shot("6-pauza")
    assert me._pos() == (1000, 700) and target()["box"] is False
    me.click(704, 18)       # oroldagi "Davom etish"
    until(lambda: target()["clicks"] == 1, 20)
    assert server.results[0][1]["status"] == "interrupted"


@pytest.mark.skipif(base.PYTHON != sys.executable, reason="koordinatalar Linux shriftiga moslangan")
def test_first_start_settings(tmp_path):
    """Birinchi ochilish: sozlamalar o'zi chiqadi, kalit kiritiladi, tekshiriladi va saqlanadi."""
    server = FakeLive([])
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.json").write_text(json.dumps({"base_urls": {"gemini_live": server.url}}))
    process = subprocess.Popen([sys.executable, "-m", "controlwin"], cwd=Path(__file__).parent.parent,
                               env=dict(os.environ, CONTROLWIN_HOME=str(home)))
    try:
        until(lambda: desktop.active_window() == "Control Win - Sozlamalar")
        time.sleep(0.6)
        me = person()
        me.type_text("AIza-sinov-kaliti")       # kalit maydoni o'zi tanlangan bo'ladi
        me.hotkey("tab")
        me.hotkey("tab")
        me.hotkey("space")                      # "Tekshirish"
        until(lambda: server.setups)
        time.sleep(0.8)
        shot("7-sozlama")
        me.hotkey("enter")
        until(lambda: json.loads((home / "kalitlar.json").read_text()).get("gemini") == "AIza-sinov-kaliti"
              and not json.loads((home / "config.json").read_text()).get("keys"))
        time.sleep(0.5)
        shot("8-tayyor")
        second = subprocess.Popen([sys.executable, "-m", "controlwin"], cwd=Path(__file__).parent.parent,
                                  env=dict(os.environ, CONTROLWIN_HOME=str(home)))
        time.sleep(1.5)
        shot("9-ikkinchi-nusxa")
        me.hotkey("enter")
        assert second.wait(5) == 0 and process.poll() is None
    finally:
        process.terminate()
        process.wait(5)
        server.close()
