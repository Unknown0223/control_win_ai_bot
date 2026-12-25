@echo off
chcp 65001 >nul
title Control Win
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" if exist ".venv\tayyor.txt" (
  ".venv\Scripts\python.exe" -c "import edge_tts, miniaudio" >nul 2>&1 && goto run
)

set "PY="
for %%V in (3.13 3.14 3.12 3.15) do (
  if not defined PY py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
)
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python topilmadi. O'rnatilmoqda...
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
  if errorlevel 1 (
    echo.
    echo Avtomatik o'rnatib bo'lmadi. https://www.python.org/downloads/ dan Python o'rnating
    echo va "Add python.exe to PATH" katagini belgilang. Keyin bu faylni qayta oching.
    pause
    exit /b 1
  )
  set "PY="%LOCALAPPDATA%\Programs\Python\Python313\python.exe""
)

echo Birinchi ishga tushirish: kerakli qismlar yuklanmoqda, bir necha daqiqa kuting...
%PY% -m venv .venv || goto fail
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto fail
echo ok> ".venv\tayyor.txt"

:run
start "" ".venv\Scripts\pythonw.exe" -m controlwin
exit /b 0

:fail
echo.
echo O'rnatishda xato chiqdi. Internetni tekshirib, faylni qayta oching.
pause
exit /b 1
