"""Mahalliy qo'shiqni topish va o'zi qo'yish. Ekvalayzer shu ijrodan balandlik oladi."""
from __future__ import annotations

import math
import re
import threading
from pathlib import Path

SONG_EXT = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}
SONG_HINTS = ("qo'shiq", "qoshiq", "qo‘shiq", "qoʻshiq", "song", "musiqa", "music", "trek", "ijro")
STOP_WORDS = {
    "qo'shiq", "qoshiq", "qo‘shiq", "qoʻshiq", "qo'shiqni", "qoshiqni", "song", "musiqa", "music",
    "trek", "ijro", "ijrosida", "qo'yib", "qoyib", "qo'y", "qoy", "ber", "play", "the", "bir",
    "shu", "iltimos", "please", "menga",
}


def wants_song(text: str) -> bool:
    """Foydalanuvchi qo'shiq qo'yishni so'radimi."""
    low = (text or "").casefold()
    if any(hint in low for hint in SONG_HINTS):
        return True
    return bool(re.search(r"\bqo['‘’ʻ]?y(ib ber)?\b", low))


def find_song(query: str, folders: list[Path] | None = None) -> Path | None:
    """Nomida so'rov yoki so'rovdagi asosiy so'zlar bor birinchi audio fayl."""
    needle = (query or "").strip().casefold()
    if not needle:
        return None
    words = [word for word in re.findall(r"[0-9a-zA-Z\u00C0-\u024F\u0400-\u04FF']+", needle)
             if len(word) > 2 and word not in STOP_WORDS]
    best: tuple[int, Path] | None = None
    for folder in folders or default_music_folders():
        if not folder.is_dir():
            continue
        try:
            files = list(folder.rglob("*"))
        except OSError:
            continue
        for path in files:
            if path.suffix.lower() not in SONG_EXT:
                continue
            stem = path.stem.casefold()
            if needle in stem:
                return path
            hits = sum(1 for word in words if word in stem)
            need = 1 if len(words) <= 1 else 2
            if hits >= need and (best is None or hits > best[0]):
                best = (hits, path)
    return None if best is None else best[1]


def default_music_folders() -> list[Path]:
    home = Path.home()
    return [home / "Music", home / "Desktop", home / "Downloads", home / "Musiqa"]


def equalizer_bars(playing: bool, level: float, phase: float = 0.0) -> list[float]:
    """Bo'sh holatda 5 ta past ustun, qo'shiqda 9 ta jonli ustun."""
    count = 9 if playing else 5
    level = min(max(level, 0.0), 1.0)
    bars = []
    for i in range(count):
        wave = 0.45 + 0.55 * abs(math.sin(phase * (1 + i * 0.17) + i * 0.9))
        bars.append((0.12 if not playing else 0.18) + level * wave)
    return bars


class MusicPlayer:
    """Bitta qo'shiqni fonda ijro etadi."""

    def __init__(self):
        self.playing = False
        self.title = ""
        self.level = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def play(self, path: Path) -> None:
        self.stop()
        self._stop.clear()
        self.title = path.stem
        self.playing = True
        self._thread = threading.Thread(target=self._run, args=(path,), daemon=True, name="qoshiq")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.playing = False
        self.level = 0.0
        try:
            from .audio import _sounddevice
            _sounddevice().stop()
        except Exception:
            pass

    def _run(self, path: Path) -> None:
        try:
            import miniaudio
            import numpy as np
            from .audio import OUT_RATE, _sounddevice
            decoded = miniaudio.decode_file(str(path), nchannels=1, sample_rate=OUT_RATE,
                                            output_format=miniaudio.SampleFormat.SIGNED16)
            pcm = np.frombuffer(decoded.samples.tobytes(), dtype=np.int16)
            sd = _sounddevice()
            step = OUT_RATE // 20
            sd.play(pcm, OUT_RATE)
            for start in range(0, len(pcm), step):
                if self._stop.is_set():
                    sd.stop()
                    break
                chunk = pcm[start:start + step]
                if len(chunk):
                    self.level = min(float(np.abs(chunk).mean()) / 8000, 1.0)
                self._stop.wait(step / OUT_RATE)
            sd.wait()
        except Exception:
            self.level = 0.0
        finally:
            self.playing = False
            self.level = 0.0


player = MusicPlayer()
