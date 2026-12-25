"""Ekranni suratga olish, o'zgarishni sezish va koordinatalarni aylantirish."""
from __future__ import annotations

import base64
import io
import sys
import threading
import time
from dataclasses import dataclass

import mss
import numpy as np
from PIL import Image


def make_dpi_aware() -> None:
    """Windows masshtabi (125%, 150%) koordinatalarni siljitmasligi uchun. Qt'dan oldin chaqiriladi."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()


@dataclass
class Frame:
    image: Image.Image           # modelga yuboriladigan (kichraytirilgan) rasm
    left: int                    # ekranning haqiqiy boshlanish nuqtasi
    top: int
    width: int                   # ekranning haqiqiy o'lchami
    height: int
    signature: np.ndarray        # taqqoslash uchun kichik kulrang nusxa

    def jpeg(self, quality: int = 72) -> bytes:
        buf = io.BytesIO()
        self.image.save(buf, "JPEG", quality=quality)
        return buf.getvalue()

    def b64(self, quality: int = 72) -> str:
        return base64.b64encode(self.jpeg(quality)).decode("ascii")


def difference(a: np.ndarray | None, b: np.ndarray | None) -> float:
    """Ikki kadr orasidagi farq: 0 = bir xil, 1 = butunlay boshqa."""
    if a is None or b is None or a.shape != b.shape:
        return 1.0
    return float((np.abs(a.astype(np.int16) - b.astype(np.int16)) > 12).mean())


def foreground_center() -> tuple[int, int] | None:
    from .observe import foreground_center as _center
    return _center()


class Screen:
    """Faol oynaning monitorini suratga oladi. mss oqimga bog'liq, shuning uchun har oqimda alohida ochiladi."""

    def __init__(self, max_side: int = 1366):
        self.max_side = max_side
        self.own: tuple[int, int, int, int] | None = None   # orolning joyi: uning harakati "ekran o'zgardi" emas
        self._local = threading.local()
        self._chosen: dict | None = None
        self._lock = threading.Lock()

    def _sct(self):
        if not hasattr(self._local, "sct"):
            self._local.sct = mss.MSS() if hasattr(mss, "MSS") else mss.mss()
        return self._local.sct

    def all_monitors(self) -> list[dict]:
        monitors = list(self._sct().monitors[1:])
        monitors.sort(key=lambda m: (not bool(m.get("is_primary")), m.get("left", 0), m.get("top", 0)))
        return monitors

    def _primary(self, monitors: list[dict]) -> dict:
        primary = next((m for m in monitors if m.get("is_primary")), None)
        if primary:
            return primary
        return next((m for m in monitors if m["left"] == 0 and m["top"] == 0), monitors[0])

    def follow_active(self) -> dict:
        """Surat faol oyna turgan monitorga o'tadi. 2 va undan ko'p ekranda ham shu."""
        from .observe import pick_monitor
        monitors = self.all_monitors()
        point = foreground_center()
        with self._lock:
            previous = self._chosen
        if point:
            chosen = pick_monitor(monitors, *point)
        else:
            chosen = previous or self._primary(monitors)
        with self._lock:
            self._chosen = chosen
        return chosen

    def monitor(self) -> dict:
        monitors = self.all_monitors()
        with self._lock:
            chosen = self._chosen
        if chosen:
            match = next((m for m in monitors if m["left"] == chosen["left"] and m["top"] == chosen["top"]), None)
            if match:
                return match
        return self._primary(monitors)

    def grab(self, region: tuple[int, int, int, int] | None = None, max_side: int | None = None) -> Frame:
        if region:
            left, top, width, height = region
        else:
            mon = self.monitor()
            left, top, width, height = mon["left"], mon["top"], mon["width"], mon["height"]
        shot = self._sct().grab({"left": left, "top": top, "width": width, "height": height})
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        limit = max_side or self.max_side
        scale = limit / max(image.size)
        if scale < 1 or region:
            size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
            image = image.resize(size, Image.Resampling.LANCZOS)
        signature = np.asarray(image.convert("L").resize((192, 108), Image.Resampling.BILINEAR))
        if self.own and not region:
            x, y, w, h = self.own
            signature = signature.copy()
            signature[max(round((y - top) / height * 108) - 1, 0):max(round((y + h - top) / height * 108) + 1, 0),
                      max(round((x - left) / width * 192) - 1, 0):max(round((x + w - left) / width * 192) + 1, 0)] = 0
        return Frame(image, left, top, width, height, signature)

    def wait_until_stable(self, timeout: float = 2.5, first_delay: float = 0.12, cancelled=lambda: False) -> Frame:
        """Amaldan keyin ekran tinchlanishini kutadi. Tez ishlagan ilovada deyarli kutmaydi."""
        end = time.monotonic() + timeout
        time.sleep(first_delay)
        previous = self.grab()
        while time.monotonic() < end and not cancelled():
            time.sleep(0.1)
            current = self.grab()
            if difference(previous.signature, current.signature) < 0.004:
                return current
            previous = current
        return previous


class Mapper:
    """Model koordinatalarini haqiqiy ekran nuqtalariga o'tkazadi."""

    def __init__(self, mode: str = "norm"):
        self.mode = mode
        self.frame: Frame | None = None
        self.zoom: Frame | None = None

    def _point(self, frame: Frame, x: float, y: float) -> tuple[int, int]:
        if self.mode == "pixel":
            fx, fy = x / frame.image.width, y / frame.image.height
        else:
            fx, fy = x / 1000, y / 1000
        if not (-0.02 <= fx <= 1.02 and -0.02 <= fy <= 1.02):
            raise ValueError(f"koordinata ekrandan tashqarida: ({x}, {y})")
        fx, fy = min(max(fx, 0), 1), min(max(fy, 0), 1)
        px = frame.left + min(int(fx * frame.width), frame.width - 1)
        py = frame.top + min(int(fy * frame.height), frame.height - 1)
        return px, py

    def to_screen(self, x: float, y: float, in_zoom: bool = False) -> tuple[int, int]:
        frame = self.zoom if in_zoom and self.zoom else self.frame
        if frame is None:
            raise ValueError("hali kadr olinmagan")
        return self._point(frame, float(x), float(y))

    def to_model(self, px: int, py: int) -> tuple[int, int]:
        frame = self.frame
        fx, fy = (px - frame.left) / frame.width, (py - frame.top) / frame.height
        if self.mode == "pixel":
            return round(fx * frame.image.width), round(fy * frame.image.height)
        return round(fx * 1000), round(fy * 1000)
