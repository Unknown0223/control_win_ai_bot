"""Ovoz egasini mahalliy tanish. AI chaqirilmaydi, token ketmaydi."""
from __future__ import annotations

import numpy as np

RATE = 16000
MATCH = 0.93


def embed(pcm: bytes) -> list[float]:
    """Qisqa ovozdan spektr izi: bir xil odam yaqin, boshqa odam uzoq."""
    samples = np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    if samples.size < RATE // 4:
        return []
    samples = samples - samples.mean()
    peak = float(np.max(np.abs(samples))) or 1.0
    samples = samples / peak
    window = np.hanning(512)
    hop = 256
    bands = []
    for start in range(0, samples.size - 512, hop):
        frame = samples[start:start + 512] * window
        spec = np.abs(np.fft.rfft(frame)) + 1e-6
        bands.append(np.log(spec[:64]))
    if not bands:
        return []
    stacked = np.stack(bands)
    mag = np.exp(stacked.mean(0))
    freqs = np.linspace(0, 1, mag.size)
    centroid = float(np.sum(freqs * mag) / (np.sum(mag) or 1.0))
    peak = float(freqs[int(np.argmax(mag))])
    feat = np.concatenate([stacked.mean(0), stacked.std(0), [centroid * 4, peak * 4]])
    norm = float(np.linalg.norm(feat)) or 1.0
    return (feat / norm).astype(np.float32).tolist()


def same_speaker(enrolled: list[float], heard: list[float], threshold: float = MATCH) -> bool:
    if not enrolled or not heard or len(enrolled) != len(heard):
        return False
    a, b = np.asarray(enrolled, np.float32), np.asarray(heard, np.float32)
    score = float(np.dot(a, b) / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1.0))
    return score >= threshold


def owner_speaking(settings, pcm: bytes) -> bool:
    """Egasining ovozi yozilmagan bo'lsa, qulf o'chiq: hamma gapira oladi."""
    prints = getattr(settings, "voice_prints", None) or []
    if not getattr(settings, "voice_lock", False) or not prints:
        return True
    heard = embed(pcm)
    return any(same_speaker(item, heard) for item in prints if item)


class OwnerGate:
    """Jonli suhbatda boshqa odam ovozini jimlikka aylantiradi. AI chaqirilmaydi."""

    def __init__(self, settings):
        self.settings = settings
        self.reset()

    def reset(self) -> None:
        self._recent = bytearray()

    def feed(self, chunk: bytes) -> bytes:
        prints = getattr(self.settings, "voice_prints", None) or []
        if not getattr(self.settings, "voice_lock", False) or not prints:
            return chunk
        self._recent.extend(chunk)
        window = RATE * 2
        if len(self._recent) > window:
            del self._recent[:-window]
        if len(self._recent) < RATE:
            return b"\0" * len(chunk)
        if owner_speaking(self.settings, bytes(self._recent)):
            return chunk
        return b"\0" * len(chunk)
