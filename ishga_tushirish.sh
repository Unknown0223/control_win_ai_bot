#!/bin/sh
# macOS va Linux uchun
cd "$(dirname "$0")" || exit 1
if [ ! -f .venv/tayyor.txt ] || ! .venv/bin/python -c "import edge_tts, miniaudio" >/dev/null 2>&1; then
  echo "Birinchi ishga tushirish: kerakli qismlar yuklanmoqda..."
  python3 -c "import sys; sys.exit(sys.version_info < (3, 11))" || { echo "Python 3.11 yoki yangiroq kerak."; exit 1; }
  python3 -m venv .venv && .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt || exit 1
  echo ok > .venv/tayyor.txt
fi
exec .venv/bin/python -m controlwin
