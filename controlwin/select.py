"""Foydalanuvchi belgilagan joy: doira yoki to'rtburchak, keyin shu bo'yicha vazifa."""
from __future__ import annotations

import re

_BOX = re.compile(r"left=(-?\d+),\s*top=(-?\d+),\s*right=(-?\d+),\s*bottom=(-?\d+)")


pending: tuple[str, int, int, int, int] | None = None


def hold(shape: str, x: int, y: int, x2: int, y2: int) -> None:
    global pending
    pending = (shape, x, y, x2, y2)


def take_task(command: str) -> str:
    """Keyingi yozma buyruqqa belgini qo'shadi va belgini oladi."""
    text = peek_task(command)
    clear()
    return text


def peek_task(command: str) -> str:
    if not pending:
        return command
    return selection_task(command, *pending)


def clear() -> None:
    global pending
    pending = None


def normalize_box(x: int, y: int, x2: int, y2: int) -> tuple[int, int, int, int]:
    return min(x, x2), min(y, y2), max(x, x2), max(y, y2)


def selection_task(command: str, shape: str, x: int, y: int, x2: int, y2: int) -> str:
    """Belgilangan chegarani buyruqqa qo'shadi."""
    if shape == "circle":
        radius = max(int(((x2 - x) ** 2 + (y2 - y) ** 2) ** 0.5), 14)
        left, top, right, bottom = x - radius, y - radius, x + radius, y + radius
    else:
        left, top, right, bottom = normalize_box(x, y, x2, y2)
    kind = "doira" if shape == "circle" else "to'rtburchak"
    return (f"{command.strip()}\n\nUser marked a {shape} ({kind}) on the screen: "
            f"left={left}, top={top}, right={right}, bottom={bottom}. "
            "Work only inside this marked region. "
            "A close-up of this marked region is attached. "
            "If the user asks to read it, read that text aloud.")


def region_box(text: str) -> tuple[int, int, int, int] | None:
    """Buyruqdagi belgi: (left, top, width, height). Belgisi bo'lmasa None."""
    match = _BOX.search(text or "")
    if not match:
        return None
    left, top, right, bottom = (int(part) for part in match.groups())
    return left, top, max(1, right - left), max(1, bottom - top)
