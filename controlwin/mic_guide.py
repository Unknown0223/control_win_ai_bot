"""Mikrofon va nutq yo'riqnomasi. Matn Windows tiliga qarab."""
from __future__ import annotations

import sys

MIC_SETTINGS = "ms-settings:privacy-microphone"
SPEECH_SETTINGS = "ms-settings:speech"

_GUIDE = {
    "uz": (
        "Control Win o'rnatilgan dastur. Windows mikrofon ruxsatini o'zi bermaydi.\n"
        "1. «Mikrofon ruxsati» ni bosing.\n"
        "2. Mikrofon kirishini yoqing.\n"
        "3. «Ish stoli ilovalariga mikrofondan foydalanishga ruxsat bering» ni yoqing. "
        "Shu qator Control Win ga tegishli.\n"
        "4. Ismni tushunishi uchun «Nutq sozlamalari» da nutq tilini o'rnating. "
        "Til bo'lmasa, kalit qo'yilgan bo'lsa zaxira AI ishlatiladi."
    ),
    "ru": (
        "Control Win — установленная программа. Windows сам не выдаёт доступ к микрофону.\n"
        "1. Нажмите «Доступ к микрофону».\n"
        "2. Включите доступ к микрофону.\n"
        "3. Включите «Разрешить классическим приложениям доступ к микрофону». "
        "Эта строка нужна для Control Win.\n"
        "4. Чтобы программа слышала имя, откройте «Параметры речи» и установите язык речи. "
        "Если языка нет, а ключ указан, используется запасной ИИ."
    ),
    "en": (
        "Control Win is an installed desktop app. Windows does not grant the microphone by itself.\n"
        "1. Press Microphone access.\n"
        "2. Turn microphone access on.\n"
        "3. Turn on “Let desktop apps access your microphone”. That switch is for Control Win.\n"
        "4. To hear the wake name, open Speech settings and install a speech language. "
        "If no language is installed and a key is saved, backup AI is used."
    ),
}

_MIC_BUTTON = {"uz": "Mikrofon ruxsati", "ru": "Доступ к микрофону", "en": "Microphone access"}
_SPEECH_BUTTON = {"uz": "Nutq sozlamalari", "ru": "Параметры речи", "en": "Speech settings"}


def ui_language(lang_id: int | None = None) -> str:
    """Windows interfeys tili: uz, ru yoki en."""
    if lang_id is None:
        if sys.platform != "win32":
            return "en"
        import ctypes
        lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    primary = int(lang_id) & 0x3FF
    return {0x43: "uz", 0x19: "ru", 0x09: "en"}.get(primary, "en")


def microphone_guide(lang: str | None = None) -> str:
    return _GUIDE.get(lang or ui_language(), _GUIDE["en"])


def mic_button(lang: str | None = None) -> str:
    return _MIC_BUTTON.get(lang or ui_language(), _MIC_BUTTON["en"])


def speech_button(lang: str | None = None) -> str:
    return _SPEECH_BUTTON.get(lang or ui_language(), _SPEECH_BUTTON["en"])
