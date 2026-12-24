"""Tizimni tekshirish: muammo bo'lsa, aynan nima ishlamayotganini ko'rsatadi. Kalit va ekran rasmi yozilmaydi."""
from __future__ import annotations

import asyncio
import platform
import sys

from . import __version__, desktop
from .config import data_dir


def _screen() -> str:
    from .screen import Screen
    frame = Screen().grab()
    return f"{frame.width}x{frame.height}, {'rasm bor' if frame.signature.any() else 'rasm butunlay qora'}"


def _controls() -> str:
    if not desktop.IS_WIN:
        return "faqat Windows'da"
    import os
    import uiautomation
    uiautomation.Logger.SetLogFile(os.devnull)      # aks holda joriy papkaga jurnal yozadi
    with uiautomation.UIAutomationInitializerInThread():
        return f"{len(uiautomation.GetRootControl().GetChildren())} ta oyna ko'rindi"


def _com() -> str:
    """Tugma nomlarini o'qish shu qatlamga tayanadi."""
    if not desktop.IS_WIN:
        return "faqat Windows'da"
    import comtypes.client
    return f"{comtypes.client.GetModule('stdole2.tlb').__name__}, kesh: {comtypes.client.gen_dir or 'xotirada'}"


def _audio() -> str:
    from .audio import _sounddevice
    devices = _sounddevice().query_devices()
    return f"mikrofon: {sum(d['max_input_channels'] > 0 for d in devices)}, " \
           f"karnay: {sum(d['max_output_channels'] > 0 for d in devices)}"


def _https() -> str:
    import httpx
    return f"HTTP {httpx.get('https://generativelanguage.googleapis.com/', timeout=15).status_code}"


def _live() -> str:
    """Kalitsiz ulanish: server kalit so'rasa, demak yo'l ochiq."""
    import websockets

    async def knock() -> str:
        url = ("wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta."
               "GenerativeService.BidiGenerateContent")
        try:
            async with websockets.connect(url, open_timeout=15, close_timeout=2) as ws:
                await ws.send("{}")
                await asyncio.wait_for(ws.recv(), 10)
        except websockets.exceptions.ConnectionClosed as error:
            return f"server javob berdi ({error.rcvd.code if error.rcvd else 'uzildi'})"
        except websockets.exceptions.InvalidStatus as error:
            return f"server javob berdi (HTTP {error.response.status_code})"
        return "ochiq"
    return asyncio.run(knock())


def _keyboard() -> str:
    from .control import Controller
    return f"kursor {Controller()._pos()}"


def report() -> str:
    lines = [f"Control Win {__version__}", f"Tizim: {platform.platform()}, {platform.machine()}",
             f"Python {platform.python_version()}, {'exe' if getattr(sys, 'frozen', False) else 'manba'}"]
    for title, check in (("Ekran", _screen), ("Sichqoncha va klaviatura", _keyboard), ("COM", _com),
                         ("Tugma nomlari", _controls), ("Ovoz qurilmalari", _audio),
                         ("Internet (HTTPS)", _https), ("Gemini Live", _live)):
        try:
            lines.append(f"[OK]   {title}: {check()}")
        except Exception as error:      # aynan shu xatolarni ko'rsatish uchun yozilgan
            lines.append(f"[XATO] {title}: {type(error).__name__}: {error}")
    return "\n".join(lines) + "\n"


def save_report() -> str:
    path = data_dir() / "tekshiruv.txt"
    path.write_text(report(), "utf-8")
    return str(path)
