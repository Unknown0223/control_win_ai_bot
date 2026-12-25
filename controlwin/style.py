"""Umumiy ranglar, belgilar va kichik chizish yordamchilari."""
from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

from .avatar import Avatar, is_light
from .config import data_dir

BLACK, TEXT, MUTED = "#07080b", "#f4f5f7", "#9aa1ae"
GREEN, RED = "#4cd787", "#ff8080"
SKINS = {
    "qora": ("#07080b", "#f4f5f7"),
    "oq": ("#f4f5f7", "#14161c"),
    "shisha": ("#1a2230", "#f4f5f7"),
    "tun": ("#101828", "#e8eefc"),
}


def shell_fill(skin: str) -> str:
    """Orol qobig'ining fon rangi."""
    return SKINS.get(skin, SKINS["qora"])[0]


def shell_text(skin: str) -> str:
    return SKINS.get(skin, SKINS["qora"])[1]


def safe_color(value, default: str) -> str:
    return value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else default


def on_accent(accent: str) -> str:
    """Rangli tugma ustida o'qiladigan yozuv rangi."""
    return "#14161c" if is_light(QColor(accent)) else "#ffffff"


def paint_icon(p: QPainter, kind: str, color: str) -> None:
    """18x18 katakka belgi chizadi."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    line = lambda *points: p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
    if kind == "mic":
        p.drawRoundedRect(QRectF(6.3, 1.8, 5.4, 8.6), 2.7, 2.7)
        p.drawArc(QRectF(3.6, 4.6, 10.8, 8.8), 180 * 16, 180 * 16)
        line((9, 13.4), (9, 16.2))
    elif kind == "stop":
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(5, 5, 8, 8), 1.6, 1.6)
    elif kind == "pause":
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(5.2, 4.4, 2.4, 9.2), 0.8, 0.8)
        p.drawRoundedRect(QRectF(10.4, 4.4, 2.4, 9.2), 0.8, 0.8)
    elif kind == "play":
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(6.2, 4.4), QPointF(13.4, 9), QPointF(6.2, 13.6)]))
    elif kind == "send":
        line((9, 14.5), (9, 3.8))
        line((4.6, 8.2), (9, 3.8), (13.4, 8.2))
    elif kind == "up":
        line((4.4, 11.2), (9, 6.6), (13.6, 11.2))
    elif kind == "settings":
        for y, x in ((4.8, 11.5), (9, 6.3), (13.2, 10.2)):
            line((2.6, y), (15.4, y))
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x, y), 1.7, 1.7)
    elif kind == "ai":
        for x, y, r in ((7.6, 9.8, 5.4), (14.2, 4.0, 2.2)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            k = r * 0.28
            p.drawPolygon(QPolygonF([QPointF(x + a, y + b) for a, b in (
                (0, -r), (k, -k), (r, 0), (k, k), (0, r), (-k, k), (-r, 0), (-k, -k))]))
    elif kind == "look":
        p.drawEllipse(QRectF(2.6, 2.6, 12.8, 12.8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(6.0, 6.2, 1.9, 4.4), 0.9, 0.9)
        p.drawRoundedRect(QRectF(10.1, 6.2, 1.9, 4.4), 0.9, 0.9)
    elif kind == "control":
        p.drawPolygon(QPolygonF([QPointF(4.4, 3.2), QPointF(14.2, 9), QPointF(9.4, 10.2), QPointF(7.0, 14.8)]))
    elif kind == "attach":
        p.drawRoundedRect(QRectF(5.2, 2.4, 7.6, 13.0), 1.6, 1.6)
        line((7.2, 6.2), (10.8, 6.2))
        line((7.2, 9.0), (10.8, 9.0))
        line((7.2, 11.8), (9.6, 11.8))
    elif kind == "mark":
        p.drawRoundedRect(QRectF(3.4, 4.2, 11.2, 9.4), 2.0, 2.0)
        p.drawEllipse(QRectF(6.2, 6.0, 5.6, 5.6))
    elif kind == "person":
        p.drawEllipse(QRectF(6, 2.6, 6, 6))
        p.drawArc(QRectF(3, 10.6, 12, 10), 0, 180 * 16)


def icon(kind: str, color: str = "#c9ced8", size: int = 18) -> QIcon:
    pix = QPixmap(size * 3, size * 3)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.scale(size * 3 / 18, size * 3 / 18)
    paint_icon(p, kind, color)
    p.end()
    return QIcon(pix)


def avatar_pixmap(shape: str, color: str, size: int, background: str = "", scale: float = 0.62) -> QPixmap:
    """Harakatsiz avatar: dastur belgisi va sozlamalardagi tanlov tugmalari uchun."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if background:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(background))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
    Avatar(shape, color, 1).paint(p, size / 2, size / 2, size * scale)
    p.end()
    return pix


def app_icon(shape: str = "bulut", color: str = "#2a7fff") -> QIcon:
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(avatar_pixmap(shape, color, size, BLACK, 0.78))
    return result


def mark(name: str, color: str, points: list[tuple[int, int]]) -> str:
    """Kichik chiziqli belgi rasmi: Qt uslubi uni faqat fayldan o'qiydi."""
    path = data_dir() / f"{name}-{color.strip('#')}.png"
    if not path.exists():
        pix = QPixmap(44, 44)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(color), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
        p.end()
        pix.save(str(path))
    return path.as_posix()
