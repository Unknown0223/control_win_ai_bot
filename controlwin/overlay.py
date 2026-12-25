"""Ekran ustidagi qatlamlar: chizmalar, yozuvlar va AI kursorining yog'dusi. Sichqonchani o'tkazib yuboradi."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

from . import desktop
from .config import Settings
from .style import safe_color


def _flags():
    flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
             | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
    if desktop.IS_LINUX:    # ayrim oyna boshqaruvchilari bosishni o'tkazmaydigan ramka qo'shadi
        flags |= Qt.WindowType.BypassWindowManagerHint
    return flags


class _Layer(QWidget):
    def __init__(self, settings: Settings):
        super().__init__(None, _flags())
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


class Overlay(_Layer):
    """Butun ekran ustidagi shaffof qatlam: doira, ramka, strelka va yozuv."""

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.items: list[dict] = []
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self._tick)

    def add(self, item: dict) -> None:
        geo = QApplication.primaryScreen().virtualGeometry()
        self.setGeometry(geo)
        now = time.monotonic()
        self.items.append(dict(item, born=now, until=now + item.get("seconds", 8)))
        self.show()
        self.raise_()
        self.timer.start()
        self.update()

    def clear(self) -> None:
        self.items = []
        self.timer.stop()
        self.hide()

    def _tick(self) -> None:
        now = time.monotonic()
        kept = [i for i in self.items if i["until"] > now]
        # Faqat paydo bo'lish va so'nish paytida qayta chiziladi.
        if len(kept) != len(self.items) or any(now - i["born"] < 0.4 or i["until"] - now < 0.3 for i in kept):
            self.items = kept
            self.update()
        if not kept:
            self.clear()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(self.settings.avatar_color)
        origin, now = self.geometry().topLeft(), time.monotonic()
        for item in self.items:
            start = QPointF(item["x"] - origin.x(), item["y"] - origin.y())
            end = QPointF(item["x2"] - origin.x(), item["y2"] - origin.y()) if "x2" in item else None
            grown = 1 - (1 - min((now - item["born"]) / 0.32, 1)) ** 3
            p.setOpacity(min(grown * 1.4, 1.0) * min(max((item["until"] - now) / 0.25, 0), 1))
            for color, width in ((QColor(255, 255, 255, 210), 7.5), (accent, 4.0)):
                p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                self._shape(p, item["shape"], start, end, grown)
            if item.get("text"):
                self._label(p, item["text"], start, item["shape"])

    @staticmethod
    def _shape(p: QPainter, shape: str, a: QPointF, b: QPointF | None, grown: float) -> None:
        if shape == "circle":
            radius = max(math.dist((a.x(), a.y()), (b.x(), b.y())), 14) if b else 30
            box = QRectF(a.x() - radius, a.y() - radius, radius * 2, radius * 2)
            p.drawArc(box, 90 * 16, -round(360 * 16 * grown))
        elif shape == "box":
            rect = QRectF(a, b).normalized() if b else QRectF(a.x() - 45, a.y() - 20, 90, 40)
            spread = 8 * (1 - grown)
            p.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread), 8, 8)
        elif shape == "arrow":
            tail, tip = (a, b) if b else (QPointF(a.x() - 90, a.y() - 70), a)
            tip = tail + (tip - tail) * max(grown, 0.05)
            angle = math.atan2(tip.y() - tail.y(), tip.x() - tail.x())
            p.drawLine(tail, tip)
            p.drawPolyline(QPolygonF([QPointF(tip.x() - 18 * math.cos(angle - s), tip.y() - 18 * math.sin(angle - s))
                                      if s else tip for s in (0.5, 0, -0.5)]))

    def _label(self, p: QPainter, text: str, at: QPointF, shape: str) -> None:
        font = QFont(self.font())
        font.setPixelSize(min(max(int(self.settings.font_size), 11), 28) + 2)
        p.setFont(font)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap)
        size = p.boundingRect(QRectF(0, 0, 320, 400), flags, text)
        box = QRectF(0, 0, size.width() + 28, size.height() + 20)
        gap = {"circle": 42, "box": 32, "arrow": 18}.get(shape, 0)
        box.moveCenter(QPointF(at.x(), at.y() + gap + box.height() / 2))
        if box.bottom() > self.height() - 6:
            box.moveCenter(QPointF(at.x(), at.y() - gap - box.height() / 2))
        box.moveLeft(min(max(box.left(), 6), max(self.width() - box.width() - 6, 6)))
        p.setPen(Qt.PenStyle.NoPen)
        for spread, alpha in ((5, 12), (3, 18), (1, 26)):       # yumshoq soya
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(box.adjusted(-spread, -spread + 3, spread, spread + 3), 10 + spread, 10 + spread)
        p.setBrush(QColor(safe_color(self.settings.background, "#ffffff")))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor(safe_color(self.settings.text_color, "#14161c")))
        p.drawText(box.adjusted(14, 0, -10, 0), flags, text)


class Halo(_Layer):
    """AI sichqonchani boshqarayotganda kursor atrofida yog'du: kim boshqarayotgani doim ko'rinib turadi."""
    SIZE = 132

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.strength, self.goal, self.ripples = 0.0, 0.0, []
        self._last, self._center = (), QPointF()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)

    def set_active(self, on: bool) -> None:
        self.goal = 1.0 if on else 0.0
        if on and not self.isVisible():
            self._follow()
            self.show()
            self.raise_()
            self.timer.start()

    def click(self) -> None:
        if self.isVisible():
            self.ripples.append(time.monotonic())

    def _follow(self) -> None:
        """Oyna ekrandan chiqmaydi: chekkada yog'du oyna ichida suriladi."""
        spot = QCursor.pos()
        screen = QApplication.screenAt(spot) or QApplication.primaryScreen()
        area = screen.geometry()
        x = min(max(spot.x() - self.SIZE // 2, area.left()), area.right() + 1 - self.SIZE)
        y = min(max(spot.y() - self.SIZE // 2, area.top()), area.bottom() + 1 - self.SIZE)
        self._center = QPointF(spot.x() - x, spot.y() - y)
        self.move(x, y)

    def _tick(self) -> None:
        self.strength += (self.goal - self.strength) * 0.18
        now = time.monotonic()
        self.ripples = [r for r in self.ripples if now - r < 0.42]
        if self.goal == 0 and self.strength < 0.03:
            self.strength = 0.0
            self.timer.stop()
            self.hide()
            return
        self._follow()
        look = (round(self.strength, 2), len(self.ripples), now if self.ripples else 0, self._center)
        if look != self._last:
            self._last = look
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = self._center
        color = QColor(self.settings.avatar_color)
        shade = lambda alpha: QColor(color.red(), color.green(), color.blue(), round(alpha * self.strength))
        glow = QRadialGradient(center, 34)
        for stop, alpha in ((0.0, 0), (0.45, 0), (0.62, 95), (1.0, 0)):     # o'rtasi ochiq: nishon to'silmaydi
            glow.setColorAt(stop, shade(alpha))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(center, 34, 34)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(shade(235), 2.4))
        p.drawEllipse(center, 19, 19)
        for born in self.ripples:
            age = (time.monotonic() - born) / 0.42
            p.setPen(QPen(shade(230 * (1 - age)), 3 * (1 - age) + 0.6))
            p.drawEllipse(center, 19 + 40 * age, 19 + 40 * age)


class SelectLayer(QWidget):
    """Foydalanuvchi kursor bilan doira yoki to'rtburchak belgilaydi. Chegara sudralganda kengayadi."""

    marked = Signal(str, int, int, int, int)

    def __init__(self, settings: Settings):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.shape = "box"
        self._start = self._now = None

    def begin(self, shape: str = "box") -> None:
        self.shape = "circle" if shape == "circle" else "box"
        self._start = self._now = None
        self.setGeometry(QApplication.primaryScreen().virtualGeometry())
        self.show()
        self.raise_()
        self.activateWindow()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.shape = "circle" if self.shape == "box" else "box"
            self.update()
            return
        self._start = event.globalPosition().toPoint()
        self._now = self._start
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._start is not None:
            self._now = event.globalPosition().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._start is None or self._now is None:
            return
        start, now = self._start, event.globalPosition().toPoint()
        self.hide()
        self.marked.emit(self.shape, start.x(), start.y(), now.x(), now.y())
        self._start = self._now = None

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self._start = self._now = None

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 40))
        if self._start is None or self._now is None:
            return
        origin = self.geometry().topLeft()
        a = QPointF(self._start.x() - origin.x(), self._start.y() - origin.y())
        b = QPointF(self._now.x() - origin.x(), self._now.y() - origin.y())
        accent = QColor(self.settings.avatar_color)
        grown = 1.0
        for color, width in ((QColor(255, 255, 255, 210), 7.5), (accent, 4.0)):
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            Overlay._shape(p, self.shape, a, b, grown)
