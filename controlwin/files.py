"""Foydalanuvchi yuborgan faylni o'qish. Maxfiy kalit so'ralmaydi."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

TEXT_EXT = {".txt", ".md", ".json", ".csv", ".log", ".py", ".html", ".htm", ".xml", ".ini", ".srt"}
LIMIT = 80_000


def read_user_file(path: str | Path) -> str:
    """Fayl nomini va o'qilgan matnni qaytaradi. O'qib bo'lmasa sababini aytadi."""
    file = Path(path)
    if not file.is_file():
        return f"{file.name}: fayl topilmadi."
    suffix = file.suffix.lower()
    try:
        if suffix in TEXT_EXT:
            body = file.read_text("utf-8", errors="replace")
        elif suffix == ".docx":
            body = _docx(file)
        elif suffix == ".pdf":
            body = _pdf(file)
        else:
            return f"{file.name}: bu turdagi faylni hali o'qiy olmayman."
    except OSError as error:
        return f"{file.name}: o'qilmadi ({error})."
    body = body.strip()
    if len(body) > LIMIT:
        body = body[:LIMIT] + "\n…"
    return f"{file.name}\n{body}" if body else f"{file.name}: fayl bo'sh."


def _pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
        pages = PdfReader(str(path)).pages
        return "\n".join((page.extract_text() or "") for page in pages)
    except Exception:
        data = path.read_bytes()
    parts = re.findall(rb"\((?:\\.|[^\\)])*\)\s*Tj", data)
    texts = []
    for part in parts:
        inner = part[1:part.rfind(b")")]
        texts.append(inner.decode("latin-1", "replace").replace("\\(", "(").replace("\\)", ")"))
    return " ".join(texts)


def _docx(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    parts = [node.text for node in root.iter() if node.text]
    return " ".join(parts)
