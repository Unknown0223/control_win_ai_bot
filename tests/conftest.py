import os
import sys
import tempfile
from pathlib import Path

os.environ["CONTROLWIN_HOME"] = tempfile.mkdtemp(prefix="controlwin-test-")
for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
    os.environ.pop(name, None)
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]
