"""Suhbat xotirasi: foydalanuvchi va yordamchi gaplari diskda saqlanadi."""
from __future__ import annotations

import json
import re
from datetime import datetime

from .config import data_dir

KEEP = 40
LIMIT = 12
_SECRET = re.compile(
    r"AIza[0-9A-Za-z_\-]{20,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|"
    r"(?:api[_-]?key|kalit)\s*[:=]\s*\S+",
    re.I)


def _clean(text: str) -> str:
    return _SECRET.sub("[yashirin]", text)


def remember(role: str, text: str) -> None:
    text = _clean((text or "").strip())
    if role not in ("user", "assistant") or not text:
        return
    path = data_dir() / "suhbat.jsonl"
    text = text[:800]
    last = _last_row(path)
    if last and last.get("role") == role and last.get("text") == text:
        return
    row = {"time": datetime.now().isoformat(timespec="seconds"), "role": role, "text": text}
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")
    _trim(path)


def _last_row(path) -> dict:
    if not path.exists():
        return {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    for line in reversed(lines):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            return row
    return {}


def recent_text(limit: int = LIMIT) -> str:
    path = data_dir() / "suhbat.jsonl"
    if not path.exists():
        return ""
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines[-max(limit, 1):]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        role, text = row.get("role"), str(row.get("text") or "").strip()
        if role in ("user", "assistant") and text:
            rows.append(f"{role}: {text}")
    if not rows:
        return ""
    return "Recent conversation (oldest first):\n" + "\n".join(rows)


def _trim(path) -> None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    if len(lines) <= KEEP:
        return
    path.write_text("\n".join(lines[-KEEP:]) + "\n", encoding="utf-8")
