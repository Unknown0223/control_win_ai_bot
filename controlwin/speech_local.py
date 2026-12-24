"""Mahalliy ovoz: ismni aniqlash va matnga o'girish. AI chaqirilmaydi."""
from __future__ import annotations

import re
import sys
import tempfile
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


def speak(text: str) -> None:
    """Javobni mahalliy ovoz bilan aytadi. AI chaqirilmaydi."""
    text = (text or "").strip()
    if sys.platform != "win32" or not text:
        return
    try:
        import comtypes.client
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        voice.Speak(text[:500], 1)      # 1 = async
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
