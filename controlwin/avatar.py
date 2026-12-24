"""Jonli avatar: tekis rangli shakl va ko'zlar. Holatga qarab nafas oladi, qaraydi, aylanadi va quvonadi.

Faqat chizish va harakat fizikasi shu yerda. Qayerda va qachon chizilishini orol (island.py) hal qiladi.
"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

POINTS = 96
_ANGLES = [2 * math.pi * i / POINTS for i in range(POINTS)]


def _union(circles) -> list[float]:
    """Bir nechta doiraning birlashmasi: bulut va gul shakllari."""
    result = []
    for a in _ANGLES:
        far = 0.0
        for x, y, r in circles:
            along = x * math.cos(a) + y * math.sin(a)
            across = r * r - (x * x + y * y - along * along)
            if across >= 0:
                far = max(far, along + math.sqrt(across))
        result.append(far)
    return result


def _hull(circles) -> list[float]:
    """Doiralarni tortib turgan rezina: burchagi yumaloq uchburchak, tomchi, kapsula."""
    points = sorted({(x + r * math.cos(a), y + r * math.sin(a)) for x, y, r in circles for a in _ANGLES})

    def half(items):
        line: list[tuple[float, float]] = []
        for p in items:
            while len(line) > 1 and ((line[-1][0] - line[-2][0]) * (p[1] - line[-2][1])
                                     - (line[-1][1] - line[-2][1]) * (p[0] - line[-2][0])) <= 0:
                line.pop()
            line.append(p)
        return line[:-1]
    edge = half(points) + half(points[::-1])
    result = []
    for a in _ANGLES:
        dx, dy, far = math.cos(a), math.sin(a), 0.0
        for (x1, y1), (x2, y2) in zip(edge, edge[1:] + edge[:1]):
            ex, ey = x2 - x1, y2 - y1
            cross = dx * ey - dy * ex
            if abs(cross) < 1e-12:
                continue
            t, u = (x1 * ey - y1 * ex) / cross, (x1 * dy - y1 * dx) / cross
            if t > 0 and -1e-9 <= u <= 1 + 1e-9:
                far = max(far, t)
        result.append(far)
    return result


def _ring(count: int, distance: float, radius: float, start: float = -90.0):
    return [(distance * math.cos(math.radians(start + 360 * i / count)),
             distance * math.sin(math.radians(start + 360 * i / count)), radius) for i in range(count)]


# nomi: (ko'rinadigan nom, radiuslar, aylanganda o'ziga mos tushadigan burchak)
SHAPES: dict[str, tuple[str, list[float], float]] = {
    "bulut": ("Bulut", _union(_ring(6, 0.56, 0.40) + [(0, 0, 0.6)]), 60),
    "gul": ("Gul", _union(_ring(4, 0.50, 0.50, -60) + [(0, 0, 0.5)]), 90),
    "doira": ("Doira", [0.94] * POINTS, 90),
    "tomchi": ("Tomchi", _hull([(0.04, 0.16, 0.80), (-0.42, -0.72, 0.18)]), 360),
    "uchburchak": ("Uchburchak", _hull(_ring(3, 0.74, 0.32)), 120),
    "kapsula": ("Kapsula", _hull([(-0.42, 0, 0.66), (0.42, 0, 0.66)]), 180),
    "olti": ("Olti burchak", _hull(_ring(6, 0.70, 0.28)), 60),
    "yulduz": ("Yulduz", [0.85 + 0.15 * math.cos(5 * (a + math.pi / 2)) for a in _ANGLES], 72),
}
COLORS = {"#2a7fff": "Ko'k", "#ff6a13": "To'q sariq", "#10c469": "Yashil", "#f5364f": "Qizil",
          "#a05cff": "Binafsha", "#ff5fa2": "Pushti", "#ffc21a": "Sariq", "#f2f4f8": "Oq"}
MOODS = ("idle", "listening", "connecting", "thinking", "working", "speaking", "paused", "confirm", "error", "done")
_TINT = {"confirm": "#ffb020", "error": "#ff4d4d"}


def mix(a: QColor, b: QColor, amount: float) -> QColor:
    amount = min(max(amount, 0.0), 1.0)
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def is_light(color: QColor) -> bool:
    r, g, b = color.redF(), color.greenF(), color.blueF()
    return 0.299 * r + 0.587 * g + 0.114 * b > 0.72


class Spring:
    """Prujina: qiymat nishonga sakrab emas, tirik narsadek yetib boradi."""
    __slots__ = ("value", "speed", "stiffness", "damping")

    def __init__(self, value: float = 0.0, stiffness: float = 170.0, damping: float = 18.0):
        self.value, self.speed, self.stiffness, self.damping = value, 0.0, stiffness, damping

    def step(self, target: float, dt: float) -> float:
        self.speed += (self.stiffness * (target - self.value) - self.damping * self.speed) * dt
        self.value += self.speed * dt
        return self.value

    def moving(self, target: float, tolerance: float) -> bool:
        return abs(target - self.value) > tolerance or abs(self.speed) > tolerance * 8


class Avatar:
    def __init__(self, shape: str = "bulut", color: str = "#2a7fff", seed: int | None = None):
        self._random = random.Random(seed)
        self.time = 0.0
        self.mood, self.since = "idle", 0.0
        self.asleep = False
        self.force_sleep = False
        self.gaze_x, self.gaze_y = Spring(0, 120, 17), Spring(0, 120, 17)
        self.lean = Spring(0, 90, 12)
        self.squash = Spring(0, 260, 13)        # musbat = yapaloq, manfiy = cho'zilgan
        self.jump = Spring(0, 210, 13)
        self.shake = Spring(0, 420, 14)
        self.spin = Spring(0, 95, 13)
        self.open = Spring(1, 520, 34)
        self.big = Spring(1, 200, 17)
        self.happy = Spring(0, 260, 26)
        self.tint = Spring(0, 60, 15)
        self._blink_at, self._blinks = 1.5, 0
        self._glance_at, self._glance = 5.0, (0.0, 0.0)
        self._turn_at = 0.0
        self._spin_goal = 0.0
        self.set_look(shape, color)
        self._radii, self._morph = list(self._goal), 0.0

    def set_look(self, shape: str, color: str) -> None:
        self.shape = shape if shape in SHAPES else "bulut"
        self._goal, self._symmetry = SHAPES[self.shape][1:]
        self._morph = 1.0
        self.base = QColor(color) if QColor(color).isValid() else QColor("#2a7fff")
        self._tint_color = QColor(self.base)

    @property
    def color(self) -> QColor:
        return mix(self.base, self._tint_color, self.tint.value)

    def set_mood(self, mood: str) -> None:
        if mood == self.mood or mood not in MOODS:
            return
        self.mood, self.since = mood, 0.0
        self._turn_at = 0.0
        if mood in _TINT:
            self._tint_color = QColor(_TINT[mood])
        if mood == "done":
            self.jump.speed -= 11
            self.squash.speed -= 5
        elif mood == "error":
            self.shake.speed += 16
        elif mood == "confirm":
            self.squash.speed -= 6
        elif mood in ("listening", "working", "connecting"):
            self.squash.speed += 5
        self._blink_at = min(self._blink_at, self.time + 0.25)

    def poke(self) -> None:
        """Bosilganda jele kabi siqiladi."""
        self.squash.speed += 9
        self._blink_at = self.time

    def step(self, dt: float, look: tuple[float, float], level: float = 0.0, still_for: float = 0.0) -> None:
        """look: kursor yo'nalishi (-1..1), level: ovoz balandligi (0..1), still_for: kursor qancha qimirlamagan."""
        dt = min(max(dt, 0.0), 0.1)
        for _ in range(max(1, math.ceil(dt / 0.012))):
            self._step(dt / max(1, math.ceil(dt / 0.012)), look, level, still_for)

    def _step(self, dt: float, look, level: float, still_for: float) -> None:
        self.time += dt
        self.since += dt
        t, mood = self.time, self.mood
        gaze_x, gaze_y = look
        lean, squash, jump, shake, eyes, big, happy, tint = gaze_x * 5, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0
        self.asleep = self.force_sleep or (mood == "idle" and still_for > 75)

        if mood == "idle" or self.force_sleep:
            squash = 0.022 * math.sin(t * 1.9)
            if self.asleep:
                gaze_x, gaze_y, eyes, lean = 0.0, 0.5, 0.0, 4 * math.sin(t * 0.7)
                squash = 0.045 * math.sin(t * 1.1)
            elif still_for > 4:                     # zerikdi: atrofga alanglaydi
                if t > self._glance_at:
                    self._glance = (self._random.uniform(-0.9, 0.9), self._random.uniform(-0.6, 0.5))
                    self._glance_at = t + self._random.uniform(1.6, 4.5)
                    if self._random.random() < 0.25:
                        self._spin_goal += self._symmetry
                gaze_x, gaze_y = self._glance
                lean = gaze_x * 6
        elif mood == "listening":
            big = 1.10 + level * 0.25
            squash = 0.03 * math.sin(t * 2.6) - level * 0.16
            lean = gaze_x * 4 + 3 * math.sin(t * 1.3)
        elif mood == "connecting":
            gaze_x, gaze_y = math.sin(t * 5.2) * 0.85, 0.0
            self._keep_turning(t, 0.42)
        elif mood == "thinking":
            side = 1 if int(self.since / 1.5) % 2 == 0 else -1
            gaze_x, gaze_y, lean = 0.7 * side, -0.85, 9.0 * side
            jump = 0.05 * math.sin(t * 4)
            self._keep_turning(t, 1.5)
        elif mood == "working":
            big, gaze_x, gaze_y = 1.05, gaze_x * 1.15, gaze_y * 1.15
            lean = gaze_x * 11
            jump = -0.09 * abs(math.sin(t * 5.4))
            squash = 0.05 * math.cos(t * 10.8)
            self._keep_turning(t, 0.8)
        elif mood == "speaking":
            squash = -0.03 * math.sin(t * 9) - level * 0.24
            jump = -level * 0.12
            happy = 1.0 if self.since % 4.2 > 3.2 else 0.0
        elif mood == "paused":
            eyes, squash = 0.52, 0.03 * math.sin(t * 1.5) + 0.03
        elif mood == "confirm":
            big, tint, gaze_y = 1.22, 1.0, gaze_y * 0.5
            shake = 0.09 * math.sin(self.since * 34) if self.since % 1.7 < 0.34 else 0.0
        elif mood == "error":
            eyes, tint, gaze_y, lean = 0.62, 1.0, 0.45, 0.0
        elif mood == "done":
            happy = 1.0
            jump = -0.13 * abs(math.sin(self.since * 7)) * max(0.0, 1 - self.since / 1.7)

        # ko'z yumish: ba'zan ikki marta
        if t > self._blink_at and not self.asleep:
            if t > self._blink_at + 0.10:
                self._blinks += 1
                again = self._blinks % 2 == 1 and self._random.random() < 0.25
                self._blink_at = t + (0.14 if again else self._random.uniform(2.2, 5.5))
            else:
                eyes = 0.0
        self.gaze_x.step(min(max(gaze_x, -1), 1), dt)
        self.gaze_y.step(min(max(gaze_y, -1), 1), dt)
        self.lean.step(lean, dt)
        self.squash.step(squash, dt)
        self.jump.step(jump, dt)
        self.shake.step(shake, dt)
        self.spin.step(self._spin_goal, dt)
        self.open.step(eyes, dt)
        self.big.step(big, dt)
        self.happy.step(happy, dt)
        self.tint.step(tint, dt)
        if self._morph:         # yangi shaklga silliq o'tish
            blend = min(1.0, dt * 9)
            self._radii = [r + (g - r) * blend for r, g in zip(self._radii, self._goal)]
            self._morph -= dt
            if self._morph <= 0:
                self._morph, self._radii = 0.0, list(self._goal)

    def _keep_turning(self, t: float, every: float) -> None:
        """Tana tishli g'ildirakdek bir qadamdan aylanadi, ko'zlar joyida qoladi."""
        if t > self._turn_at:
            self._turn_at = t + every
            self._spin_goal += self._symmetry

    def paint(self, p: QPainter, x: float, y: float, size: float) -> None:
        r = size / 2
        squash = min(max(self.squash.value, -0.35), 0.35)
        color = self.color
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(x + self.shake.value * r, y + self.jump.value * r + max(squash, 0) * r * 0.5)
        p.rotate(self.lean.value)
        p.scale(r * (1 + squash), r * (1 - squash))
        turn = math.radians(self.spin.value % 360)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(d * math.cos(a + turn), d * math.sin(a + turn))
                                 for a, d in zip(_ANGLES, self._radii)]))
        self._eyes(p, QColor("#14161c") if is_light(color) else QColor("#ffffff"), 1.25 if size < 36 else 1.0)
        p.restore()

    def _eyes(self, p: QPainter, color: QColor, zoom: float) -> None:
        gx, gy, big = self.gaze_x.value, self.gaze_y.value, self.big.value * zoom     # mayda o'lchamda ko'z yirikroq
        opened, happy = max(self.open.value, 0.0), min(max(self.happy.value, 0.0), 1.0)
        tilt = -0.32 * (gx if abs(gx) > 0.12 else 0) * 40
        for side in (-1, 1):
            # yuz burilganda narigi ko'z torayadi va yaqinlashadi: tekis shakl hajmli ko'rinadi
            turn = 1 - 0.30 * max(0.0, side * gx)
            ex = gx * 0.30 + side * 0.235 * (1 - 0.16 * abs(gx)) * (0.9 + 0.1 * big)
            ey = gy * 0.24 - 0.04
            width, height = 0.215 * turn * big, 0.50 * big
            p.save()
            p.translate(ex, ey)
            p.rotate(tilt * 0.6)
            if self.mood == "error":
                p.rotate(side * 16)
            if happy > 0.5:
                wide = 0.14 * zoom
                arc = QPainterPath(QPointF(side * 0.05 - wide, 0.09))
                arc.quadTo(QPointF(side * 0.05, -0.30 * happy), QPointF(side * 0.05 + wide, 0.09))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(color, 0.13 * zoom, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPath(arc)
            else:
                tall = max(height * min(opened, 1.25) * (1 - 0.5 * happy), 0.085)
                wide = width * (1 + 0.45 * max(0.0, 1 - opened))      # yumilganda chiziqqa aylanadi
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                corner = min(wide, tall) / 2
                p.drawRoundedRect(QRectF(-wide / 2, -tall / 2, wide, tall), corner, corner)
            p.restore()
