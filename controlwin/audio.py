"""Mikrofon va karnay. Ovoz faqat xotirada turadi, diskka yozilmaydi."""
from __future__ import annotations

import io
import threading
import wave

import numpy as np

IN_RATE, OUT_RATE, BLOCK = 16000, 24000, 1600      # 1600 namuna = 100 ms


class AudioError(Exception):
    pass


def _sounddevice():
    try:
        import sounddevice
        return sounddevice
    except (ImportError, OSError) as error:
        raise AudioError(f"Ovoz tizimi topilmadi ({error}).") from error


def loudness(pcm: bytes) -> float:
    """Ovoz balandligi 0..1 (logarifmik, quloq eshitganidek): avatar va to'lqinlar shunga qarab harakatlanadi."""
    samples = np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
    if not samples.size:
        return 0.0
    return float(min(max((np.log10(np.sqrt(np.mean(samples ** 2)) + 1) - 2.3) / 1.5, 0.0), 1.0))


class Microphone:
    """Har 100 ms da 16 kHz mono PCM bo'lagini on_chunk'ga uzatadi (audio oqimidan chaqiriladi)."""

    def __init__(self, on_chunk):
        self.on_chunk = on_chunk
        self._stream = None

    @property
    def active(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        if self._stream:
            return
        sd = _sounddevice()
        try:
            stream = sd.RawInputStream(samplerate=IN_RATE, blocksize=BLOCK, channels=1, dtype="int16",
                                       callback=lambda data, frames, when, status: self.on_chunk(bytes(data)))
            stream.start()
        except Exception as error:      # PortAudio xatolari tizimga qarab turlicha
            raise AudioError("Mikrofon ochilmadi. Ulanganini va tizim ruxsatini tekshiring.") from error
        self._stream = stream

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            stream.stop()
            stream.close()


class Speaker:
    """24 kHz PCM ijro etadi. flush() gapni darhol bo'ladi."""

    def __init__(self):
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._stream = None
        self._level = 0.0

    @property
    def level(self) -> float:
        """Hozir eshitilayotgan ovoz balandligi, jim bo'lsa 0."""
        return max(self._level, 0.02) if self.playing else 0.0

    def play(self, pcm: bytes) -> None:
        if self._stream is None:
            sd = _sounddevice()
            try:
                self._stream = sd.RawOutputStream(samplerate=OUT_RATE, channels=1, dtype="int16",
                                                  callback=self._fill)
                self._stream.start()
            except Exception as error:
                self._stream = None
                raise AudioError("Karnay ochilmadi.") from error
        with self._lock:
            self._buffer += pcm

    def _fill(self, out, frames, when, status) -> None:
        size = len(out)
        with self._lock:
            chunk = bytes(self._buffer[:size])
            del self._buffer[:size]
        out[:] = chunk + b"\0" * (size - len(chunk))
        self._level = loudness(chunk)

    @property
    def playing(self) -> bool:
        with self._lock:
            return bool(self._buffer)

    def flush(self) -> None:
        with self._lock:
            self._buffer.clear()

    def close(self) -> None:
        self.flush()
        stream, self._stream = self._stream, None
        if stream:
            stream.stop()
            stream.close()


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(IN_RATE)
        file.writeframes(pcm)
    return buf.getvalue()


class Utterances:
    """Uzluksiz ovozdan alohida gaplarni ajratadi (bosqichli rejim uchun)."""

    def __init__(self, on_utterance, silence_ms: int = 900, max_seconds: int = 30):
        self.on_utterance = on_utterance
        self.silence_blocks = silence_ms // 100
        self.max_blocks = max_seconds * 10
        self.noise = 150.0
        self.reset()

    def reset(self) -> None:
        self._before: list[bytes] = []
        self._speech: list[bytes] = []
        self._loud = self._quiet = 0

    def feed(self, chunk: bytes) -> None:
        samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
        level = float(np.sqrt(np.mean(samples ** 2))) if samples.size else 0.0
        loud = level > max(350.0, self.noise * 3)
        if not self._speech:
            if not loud:
                self.noise = self.noise * 0.95 + level * 0.05
            self._before = (self._before + [chunk])[-5:]
            self._loud = self._loud + 1 if loud else 0
            if self._loud >= 2:
                self._speech, self._quiet = list(self._before), 0
            return
        self._speech.append(chunk)
        self._quiet = 0 if loud else self._quiet + 1
        if self._quiet >= self.silence_blocks or len(self._speech) >= self.max_blocks:
            pcm, voiced = b"".join(self._speech), len(self._speech) - self._quiet
            self.reset()
            if voiced >= 4:
                self.on_utterance(pcm)


