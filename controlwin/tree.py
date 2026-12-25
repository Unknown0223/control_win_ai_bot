"""Faol oynadagi boshqaruvlar: raqam, qayta o'qish, model matni."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Control:
    number: int
    role: str
    name: str
    x: int
    y: int


def number_controls(rows: list[tuple[str, str, int, int]]) -> list[Control]:
    return [Control(i, role, name, x, y) for i, (role, name, x, y) in enumerate(rows, 1)]


def format_controls(controls: list[Control], to_model) -> list[str]:
    lines = []
    for item in controls:
        mx, my = to_model(item.x, item.y)
        lines.append(f'{item.number} {item.role} "{item.name}" ({mx},{my})')
    return lines


def find_control(controls: list[Control], number: int) -> Control | None:
    for item in controls:
        if item.number == number:
            return item
    return None


def refresh_control(cached: Control, current: list[Control]) -> Control | None:
    """Bir xil rol va nom. Bir nechta bo'lsa, eski nuqtaga eng yaqini."""
    matches = [item for item in current if item.role == cached.role and item.name == cached.name]
    if not matches:
        return None
    return min(matches, key=lambda item: (item.x - cached.x) ** 2 + (item.y - cached.y) ** 2)
