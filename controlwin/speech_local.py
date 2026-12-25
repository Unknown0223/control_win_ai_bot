"""Mahalliy ovoz: ismni aniqlash, matnga o'girish va o'zbekcha javob aytish."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import threading
from pathlib import Path

_PUNCT = re.compile(r"[^\w\s]+", re.UNICODE)
_CYR = (
    ("ё", "yo"), ("ю", "yu"), ("я", "ya"), ("ў", "o"), ("қ", "q"), ("ғ", "g"), ("ҳ", "h"),
    ("ч", "ch"), ("ш", "sh"), ("щ", "sh"), ("ц", "ts"), ("ж", "j"),
    ("а", "a"), ("б", "b"), ("в", "v"), ("г", "g"), ("д", "d"), ("е", "e"), ("з", "z"),
    ("и", "i"), ("й", "y"), ("к", "k"), ("л", "l"), ("м", "m"), ("н", "n"), ("о", "o"),
    ("п", "p"), ("р", "r"), ("с", "s"), ("т", "t"), ("у", "u"), ("ф", "f"), ("х", "h"),
    ("ъ", ""), ("ы", "i"), ("ь", ""), ("э", "e"),
)


def normalize_speech(text: str) -> str:
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", text or "")).strip().casefold()


def latin_speech(text: str) -> str:
    """Kirillcha eshitilgan ismni lotincha chaqirish ismi bilan solishtirish."""
    folded = normalize_speech(text)
    for src, dst in _CYR:
        folded = folded.replace(src, dst)
    return folded


def heard_wake(text: str, name: str) -> bool:
    needle, hay = latin_speech(name), latin_speech(text)
    return bool(needle) and needle in hay.split() or bool(needle) and hay.startswith(needle)


def command_after_wake(text: str, name: str) -> str:
    hay, needle = latin_speech(text), latin_speech(name)
    if not needle or needle not in hay:
        return (text or "").strip()
    rest = hay.split(needle, 1)[1].strip()
    return rest


_SLEEP = {"uxla", "pauza", "pause", "sleep", "spi", "spat", "pauzalash", "uxlang"}


def heard_sleep(text: str) -> bool:
    """Pauza, uxlash va shunga o'xshash buyruq."""
    hay = latin_speech(text)
    if not hay:
        return False
    words = set(hay.split())
    if words & _SLEEP:
        return True
    return "dam ol" in hay or "go to sleep" in hay or "stop listening" in hay


def recognizer_ready() -> bool:
    """Windowsda o'rnatilgan nutq tanigich bormi."""
    if sys.platform != "win32":
        return False
    try:
        import comtypes.client
        recognizer = comtypes.client.CreateObject("SAPI.SpInprocRecognizer")
        return int(recognizer.GetRecognizers().Count) > 0
    except Exception:
        return False


def transcribe_wav(wav: bytes) -> str:
    """Windows o'z nutq tanigichi. Til paketi bo'lmasa bo'sh qator."""
    if sys.platform != "win32" or not wav or not recognizer_ready():
        return ""
    path = Path(tempfile.gettempdir()) / "controlwin-tinglash.wav"
    try:
        path.write_bytes(wav)
        return _sapi_file(path) or _system_speech(path)
    except OSError:
        return ""
    finally:
        path.unlink(missing_ok=True)


def _sapi_file(path: Path) -> str:
    try:
        import comtypes.client
        recognizer = comtypes.client.CreateObject("SAPI.SpInprocRecognizer")
        stream = comtypes.client.CreateObject("SAPI.SpFileStream")
        stream.Open(str(path), 0, False)
        recognizer.AudioInputStream = stream
        context = recognizer.CreateRecoContext()
        grammar = context.CreateGrammar()
        grammar.DictationSetState(1)
        result = context.Recognize(0)
        grammar.DictationSetState(0)
        stream.Close()
        return str(result.PhraseInfo.GetText() if result else "").strip()
    except Exception:
        return ""


UZBEK_VOICE = "uz-UZ-MadinaNeural"
SPEAK_RATE = "+0%"
SPEAK_PITCH = "+0Hz"
GAPIRING_VOICE = "f1"
GAPIRING_ROLE = "assistant"
GAPIRING_MANNER = "warm"
_ENGINE = None
_ENGINE_LOCK = threading.Lock()
_OKINA = "\u02bb"          # oʻ / gʻ
_TUTUQ = "\u02bc"         # maʼlumot
_APOSTROPHES = "'`´ʻʼ‘’"
_CYR_SPEAK = (
    ("ё", "yo"), ("ю", "yu"), ("я", "ya"), ("ў", "o" + _OKINA), ("қ", "q"), ("ғ", "g" + _OKINA),
    ("ҳ", "h"), ("ч", "ch"), ("ш", "sh"), ("щ", "sh"), ("ц", "ts"), ("ж", "j"),
    ("а", "a"), ("б", "b"), ("в", "v"), ("г", "g"), ("д", "d"), ("е", "e"), ("з", "z"),
    ("и", "i"), ("й", "y"), ("к", "k"), ("л", "l"), ("м", "m"), ("н", "n"), ("о", "o"),
    ("п", "p"), ("р", "r"), ("с", "s"), ("т", "t"), ("у", "u"), ("ф", "f"), ("х", "x"),
    ("ъ", _TUTUQ), ("ы", "i"), ("ь", ""), ("э", "e"),
)


def prepare_uzbek_speech(text: str) -> str:
    """TTS o'/g' ni butun harf deb o'qishi uchun matnni tozalaydi."""
    text = (text or "").strip()
    if not text:
        return ""
    if re.search(r"[ўқғҳЎҚҒҲ]|[А-Яа-яЁё]", text):
        folded = text
        for src, dst in _CYR_SPEAK:
            folded = folded.replace(src, dst).replace(src.upper(), dst)
        text = folded
    chars = []
    for index, char in enumerate(text):
        if char not in _APOSTROPHES:
            chars.append(char)
            continue
        prev = text[index - 1] if index else ""
        chars.append(_OKINA if prev.lower() in "og" else _TUTUQ)
    text = re.sub(r"\s+", " ", "".join(chars)).strip()
    text = re.sub(r"\bYouTube\b", "Yutub", text, flags=re.I)
    text = re.sub(r"\bGoogle\b", "Gugl", text, flags=re.I)
    text = re.sub(r"\bushbu\b", "bu", text, flags=re.I)
    text = re.sub(r"\bmazkur\b", "bu", text, flags=re.I)
    text = re.sub(r"\bamalga oshirildi\b", "bajarildi", text, flags=re.I)
    mark = "[" + _OKINA + _TUTUQ + "']"
    text = re.sub(r"\bfaoliyatimni to" + mark + r"xtataman\b", "to" + _OKINA + "xtadim", text, flags=re.I)
    text = re.sub(r"\bqo" + mark + r"ymoqchiman\b", "qo" + _OKINA + "yaman", text, flags=re.I)
    if text and text[-1] not in ".!?":
        text += "."
    return text


def prepare_local_speech(text: str) -> str:
    """Gapiring inglizcha nomlarni o'zi o'qiydi: YouTube Yutubga aylantirilmaydi."""
    spoken = prepare_uzbek_speech(text)
    spoken = re.sub(r"\bYutub\b", "YouTube", spoken)
    spoken = re.sub(r"\bGugl\b", "Google", spoken)
    return spoken


def ensure_stdio() -> None:
    """Oynali yig'ilishda stdout va stderr None bo'ladi. tqdm shu yerda yozishga urinib yiqiladi."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _engine():
    """Gapiring Large bir marta yuklanadi. Keyingi javoblar shu modeldan chiqadi."""
    global _ENGINE
    ensure_stdio()
    with _ENGINE_LOCK:
        if _ENGINE is None:
            from gapiring import Gapiring
            _ENGINE = Gapiring("large", threads=2, normalize="literary")
        return _ENGINE


def _local_uzbek_pcm(text: str) -> bytes:
    """Mahalliy Gapiring ovozi: 24 kHz, 16-bit, mono PCM."""
    import numpy as np
    audio = _engine().speak(text, voice=GAPIRING_VOICE, role=GAPIRING_ROLE, manner=GAPIRING_MANNER)
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if samples.size == 0:
        raise RuntimeError("Mahalliy ovoz bo'sh.")
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    return pcm.tobytes()


def warmup_uzbek_voice() -> None:
    """Birinchi javob kechikmasin: model fonda oldindan yuklanadi."""
    def run() -> None:
        try:
            _engine()
        except Exception:
            pass
    threading.Thread(target=run, daemon=True, name="ovoz-isin").start()


def fetch_uzbek_mp3(text: str, voice: str = UZBEK_VOICE) -> bytes:
    """Microsoft neural TTS dan o'zbek MP3 oladi."""
    import asyncio
    return asyncio.run(_fetch_uzbek_mp3(text, voice))


async def _fetch_uzbek_mp3(text: str, voice: str) -> bytes:
    import edge_tts
    audio = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=SPEAK_RATE, pitch=SPEAK_PITCH).stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
    if not audio:
        raise RuntimeError("O'zbek ovoz kelmadi.")
    return bytes(audio)


def mp3_to_pcm(mp3: bytes) -> bytes:
    """MP3 ni 24 kHz mono PCM ga o'giradi."""
    import miniaudio
    decoded = miniaudio.decode(mp3, nchannels=1, sample_rate=24000,
                               output_format=miniaudio.SampleFormat.SIGNED16)
    return decoded.samples.tobytes()


def _float_pcm(audio) -> bytes:
    import numpy as np
    samples = np.asarray(audio, dtype=np.float32).reshape(-1)
    if samples.size == 0:
        return b""
    return np.clip(samples * 32767.0, -32768, 32767).astype(np.int16).tobytes()


def iter_uzbek_pcm(text: str):
    """O'zbek ovoz bo'laklari: birinchi bo'lak butun gap tugashini kutmaydi."""
    spoken = prepare_uzbek_speech(text)
    if not spoken:
        raise RuntimeError("O'zbek ovoz uchun matn yo'q.")
    pad = b"\0\0" * 1920
    try:
        local = prepare_local_speech(text)
        engine = _engine()
        yield pad
        heard = False
        for chunk in engine.stream(local, voice=GAPIRING_VOICE, role=GAPIRING_ROLE, manner=GAPIRING_MANNER):
            pcm = _float_pcm(chunk)
            if pcm:
                heard = True
                yield pcm
        if not heard:
            raise RuntimeError("Mahalliy ovoz bo'sh.")
        yield pad
        return
    except Exception:
        pcm = mp3_to_pcm(fetch_uzbek_mp3(spoken, UZBEK_VOICE))
        yield pad + pcm + pad


def synthesize_uzbek(text: str) -> bytes:
    """O'zbek ovoz: avval mahalliy Gapiring, bo'lmasa Madina. 24 kHz, 16-bit, mono PCM."""
    parts = list(iter_uzbek_pcm(text))
    if not parts:
        raise RuntimeError("O'zbek ovoz kelmadi.")
    return b"".join(parts)


def play_pcm(pcm: bytes) -> None:
    """Mahalliy javobni karnaydan chiqaradi."""
    if not pcm:
        return
    from .audio import OUT_RATE, _sounddevice
    sd = _sounddevice()
    sd.play(np_pcm(pcm), OUT_RATE)
    sd.wait()


def np_pcm(pcm: bytes):
    import numpy as np
    return np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype=np.int16)


def speak(text: str) -> None:
    """Javobni o'zbek neural ovoz bilan aytadi. Internet bo'lmasa Windows ovoziga tushadi."""
    text = (text or "").strip()
    if not text:
        return
    threading.Thread(target=_speak_now, args=(text,), daemon=True, name="gapir").start()


def _speak_now(text: str) -> None:
    try:
        play_pcm(synthesize_uzbek(text))
        return
    except Exception:
        pass
    if sys.platform != "win32":
        return
    try:
        import comtypes.client
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        voice.Speak(text, 1)      # 1 = async
    except Exception:
        pass


def _system_speech(path: Path) -> str:
    import subprocess
    wav = str(path).replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
        f"$r.SetInputToWaveFile('{wav}'); "
        "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
        "$t = $r.Recognize(); if ($t) { $t.Text }"
    )
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
            capture_output=True, text=True, timeout=20, creationflags=flags)
        return (done.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""
