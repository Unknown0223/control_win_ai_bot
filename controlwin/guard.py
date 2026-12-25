"""Himoya. Bu qoidalar modeldan mustaqil: AI aldansa ham kod darajasida ishlaydi."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .control import normalize_keys

ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"


@dataclass
class Verdict:
    level: str
    reason: str = ""


# Tizimni buzadigan buyruqlar: hech qachon bajarilmaydi.
_DESTRUCTIVE = re.compile(
    r"rm\s+-[a-z]*[rf]|\bformat\s+[a-z]:|\bdel\s+/[sfq]|\brd\s+/s|\brmdir\s+/s|\bdiskpart\b|\bmkfs\b"
    r"|\bdd\s+if=|remove-item\b.*-recurse|clear-disk|\breg\s+delete\b|\bvssadmin\b|\bcipher\s+/w"
    r"|\bbcdedit\b|:\(\)\s*\{|(curl|wget|iwr|irm|invoke-webrequest)\b.*\|\s*(sh|bash|iex|python)",
    re.I)

# Orqaga qaytarib bo'lmaydigan amallar: avval foydalanuvchidan so'raladi.
_AP = "['`\u2018\u2019\u02bb\u02bc]?"       # o'zbekcha tutuq belgisining barcha ko'rinishlari
_RISKY = re.compile(
    r"\b(delet|remov(e|ing)|eras(e|ing)|wipe|uninstall|format (the )?(disk|drive)|send|submit"
    r"|post (it|this|the|a|comment|tweet|message)|publish|pay\b|payment|purchas|buy\b|(place|confirm).{0,8}order"
    r"|order now|checkout|transfer|subscrib|unsubscrib|sign.?out|log.?out|shut.?down|restart|empty.{0,12}(trash|recycle)"
    r"|o" + _AP + r"chir|yubor|jo" + _AP + r"nat|to" + _AP + r"la(sh|y|b|ng)|sotib|xarid|buyurtma ber|chop et"
    r"|(savat|tarix).{0,12}tozala|pul.{0,12}o" + _AP + r"tkaz|e" + _AP + r"lon qil"
    r"|удал|стереть|сотри|отправ|оплат|купить|заказать|опублик|перевести (деньги|средства)|выключ|перезагруз"
    r"|l\u00f6sch|senden|bezahl|kaufen|bestell|absenden)", re.I)

_MESSENGERS = re.compile(
    r"telegram|whatsapp|discord|slack|messenger|signal|viber|skype|\bteams\b|outlook|thunderbird|gmail"
    r"|\bmail\b|почта|instagram|facebook|\bx\.com\b|twitter|linkedin|imo\b|wechat|zoom chat", re.I)

_TERMINALS = re.compile(
    r"cmd\.exe|powershell|pwsh|windowsterminal|terminal|command prompt|konsole|xterm|iterm|git bash"
    r"|командная строка|^run\b|^выполнить", re.I)

_FILES = re.compile(r"explorer\.exe|finder|nautilus|thunar|dolphin|проводник", re.I)

SAFE_TOOLS = {"say", "done", "annotate", "clear_annotations", "zoom", "wait", "scroll", "page_scroll",
              "set_style", "move_mouse", "read_file", "play_music"}

_WINDOWS_SPEAKER = re.compile(
    r"dinamik|динамик|speaker|speakers|наушник|headphones|volume mixer|"
    r"быстрые настройки|quick settings", re.I)
_MEDIA_PLACE = re.compile(
    r"youtube|brauzer|browser|video|sahifa|плеер|yandex|вкладк|tab\b", re.I)
_WINDOWS_VOLUME_ASK = re.compile(
    r"windows|tizim ovoz|kompyuter ovoz|система|компьютерн|system volume|computer volume", re.I)
_VOLUME_KEYS = {"volume_up", "volume_down", "volume_mute", "vol_up", "vol_down"}
_TAB_WORK = re.compile(r"\btab|sahifa|youtube|вкладк|oyna", re.I)
_OWN_WINDOW = re.compile(r"control win", re.I)
_YT_HOME = re.compile(r"^https?://((www|m)\.)?youtube\.com/?([?#].*)?$", re.I)
_YT_OPEN_ASK = re.compile(
    r"youtube.{0,16}och|och.{0,16}youtube|open youtube|youtube home|bosh sahifa|asosiy\s*sahifa"
    r"|youtube.{0,24}(kir|qayt)|главн\w* страниц",
    re.I)


def check(name: str, args: dict, window: str = "", request: str = "") -> Verdict:
    if name in SAFE_TOOLS:
        return Verdict(ALLOW)
    # "target" - bosiladigan tugmaning haqiqiy nomi (Windows'dan olinadi), AI aytgan gap emas.
    intent = " ".join(str(args.get(k, "")) for k in ("intent", "target"))
    blocked = _browser_guard(name, args, window, request, intent)
    if blocked:
        return blocked

    if name in ("type_text", "page_type"):
        text = str(args.get("text", ""))
        if _DESTRUCTIVE.search(text):
            return Verdict(BLOCK, "tizimni buzishi mumkin bo'lgan buyruq")
        submits = "\n" in text or bool(args.get("press_enter"))
        if submits and _TERMINALS.search(window):
            return Verdict(CONFIRM, f"terminalda buyruq bajariladi: {text.strip()[:120]}")
        if submits and _MESSENGERS.search(window):
            return Verdict(CONFIRM, f"xabar yuboriladi: {text.strip()[:120]}")
        if submits and _RISKY.search(intent):
            return Verdict(CONFIRM, str(args.get("intent") or "qaytarib bo'lmaydigan amal"))
        return _model_flag(args)

    if name == "press_keys":
        try:
            keys = set(normalize_keys(args.get("keys", "")))
        except ValueError:
            return Verdict(ALLOW)       # xatoni bajaruvchi qaytaradi
        if "delete" in keys and "shift" in keys:
            return Verdict(CONFIRM, "fayl butunlay o'chiriladi (Shift+Delete)")
        if "delete" in keys and {"ctrl", "alt"} <= keys:
            return Verdict(BLOCK, "tizim tugmalari")
        if keys & {"delete", "backspace"} and _FILES.search(window):
            return Verdict(CONFIRM, "fayl o'chiriladi")
        if "enter" in keys and _MESSENGERS.search(window):
            return Verdict(CONFIRM, "xabar yuboriladi")
        if "enter" in keys and _TERMINALS.search(window):
            return Verdict(CONFIRM, "terminaldagi buyruq bajariladi")

    if name == "open_url" and len(str(args.get("url", ""))) > 200:
        return Verdict(CONFIRM, f"juda uzun manzil ochiladi: {str(args['url'])[:120]}...")
    if name == "open_url" and _YT_HOME.match(str(args.get("url") or "").strip()) \
            and re.search(r"youtube", window, re.I) and not _YT_OPEN_ASK.search(request or ""):
        return Verdict(BLOCK, "YouTube sahifasi allaqachon ochiq. Bosh sahifaga qaytmang, joriy vazifani davom ettiring.")

    if _RISKY.search(intent):
        target = f" (tugma: {args['target']})" if args.get("target") else ""
        return Verdict(CONFIRM, f"{args.get('intent') or 'amal'}{target}")
    return _model_flag(args)


def _browser_guard(name: str, args: dict, window: str, request: str, intent: str) -> Verdict | None:
    asked = f"{request} {intent}"
    target = str(args.get("target") or "")
    media = bool(_MEDIA_PLACE.search(asked) and not _WINDOWS_VOLUME_ASK.search(request or asked))
    if name in ("click", "drag") and media and _WINDOWS_SPEAKER.search(f"{target} {window}"):
        return Verdict(BLOCK, "YouTube yoki brauzer ovozini brauzerning o'zidan sozlang. Windows karnayi emas.")
    if name == "press_keys" and media:
        try:
            keys = set(normalize_keys(args.get("keys", "")))
        except ValueError:
            keys = set()
        if keys & _VOLUME_KEYS:
            return Verdict(BLOCK, "YouTube yoki brauzer ovozini brauzerning o'zidan sozlang. Windows karnayi emas.")
    if name == "click" and _OWN_WINDOW.search(window) and _TAB_WORK.search(asked):
        return Verdict(BLOCK, "YouTube yoki brauzer tabini Control Win oynasidan yopmang. Avval brauzerni oching.")
    return None


def _model_flag(args: dict) -> Verdict:
    if args.get("risky") in (True, "true", "True", 1):
        return Verdict(CONFIRM, str(args.get("intent") or "AI bu amalni xavfli deb belgiladi"))
    return Verdict(ALLOW)
