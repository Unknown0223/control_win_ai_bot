import os
import sys
import tempfile
from pathlib import Path

import pytest

os.environ["CONTROLWIN_HOME"] = tempfile.mkdtemp(prefix="controlwin-test-")
for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(name, None)
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]


@pytest.fixture(autouse=True)
def _local_uzbek_voice(monkeypatch):
    """Sinovlar tarmoqqa chiqmasin va karnaydan ovoz chiqarmasin."""
    monkeypatch.setattr("controlwin.speech_local.fetch_uzbek_mp3",
                        lambda text, voice="uz-UZ-MadinaNeural": b"ID3test")
    monkeypatch.setattr("controlwin.speech_local.mp3_to_pcm", lambda mp3: b"\x00\x00" * 240)
    monkeypatch.setattr("controlwin.speech_local.play_pcm", lambda pcm: None)
    monkeypatch.setattr("controlwin.speech_local._engine",
                        lambda: (_ for _ in ()).throw(RuntimeError("local yo'q")),
                        raising=False)
    monkeypatch.setattr("controlwin.engine_live.iter_uzbek_pcm",
                        lambda text: iter([b"\x00\x00" * 240]), raising=False)
