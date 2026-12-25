"""Sozlamalar: AI provayderlar ro'yxati, kalitlar va foydalanuvchi tanlovlari."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

# engine:   "live"  - uzluksiz video + ovoz (Skydive'ga eng yaqin rejim)
#           "step"  - skrinshot -> amal -> skrinshot
# protocol: "gemini_live" | "gemini" | "openai_chat" | "openai_responses"
# coords:   "norm" - model 0..1000 oralig'ida koordinata beradi, "pixel" - rasm pikselida
PRESETS: dict[str, dict] = {
    "gemini_live": {
        "title": "Gemini Live - BEPUL, real vaqt, ovozli (tavsiya)",
        "engine": "live", "protocol": "gemini_live",
        "base_url": "wss://generativelanguage.googleapis.com",
        "model": "gemini-4-live", "coords": "norm",
        "key_url": "https://aistudio.google.com/api-keys",
        "note": "Bepul: daqiqasiga 65 000 token, kunlik so'rov soni bo'yicha limit e'lon qilinmagan. "
                "O'zbekcha ovozni tushunadi.",
    },
    "gemini_lite": {
        "title": "Gemini Flash-Lite - BEPUL, zaxira",
        "engine": "step", "protocol": "gemini",
        "base_url": "https://generativelanguage.googleapis.com",
        "model": "gemini-3.5-flash-lite", "coords": "norm",
        "key_url": "https://aistudio.google.com/api-keys",
        "note": "Bepul, kuniga taxminan 500 so'rov. Aniq limitni AI Studio ko'rsatadi.",
    },
    "gemini_hydrogen": {
        "title": "Gemini 4 Hydrogen - BEPUL, aqlliroq, lekin kam",
        "engine": "step", "protocol": "gemini",
        "base_url": "https://generativelanguage.googleapis.com",
        "model": "gemini-4-hydrogen", "coords": "norm",
        "key_url": "https://aistudio.google.com/api-keys",
        "note": "Bepul, lekin kuniga taxminan 20 so'rov. Pullik kalit bilan cheklov oshadi.",
    },
    "openrouter": {
        "title": "OpenRouter - BEPUL modellar",
        "engine": "step", "protocol": "openai_chat",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "google/gemma-4-31b-it:free", "coords": "norm",
        "key_url": "https://openrouter.ai/keys",
        "note": "Bepul, kuniga 50 so'rov ($10 to'ldirilsa 1000 ta).",
    },
    "openai": {
        "title": "OpenAI GPT-6.1 Terra - PULLIK (Skydive'ning asl modeli)",
        "engine": "step", "protocol": "openai_responses",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-6.1-terra", "coords": "pixel",
        "key_url": "https://platform.openai.com/api-keys",
        "note": "Pullik: 1M token uchun $1 kirish / $5 chiqish.",
    },
    "custom": {
        "title": "Boshqa (OpenAI formatidagi istalgan API)",
        "engine": "step", "protocol": "openai_chat",
        "base_url": "http://localhost:11434/v1",
        "model": "", "coords": "norm",
        "key_url": "",
        "note": "Manzil va model nomini o'zingiz yozasiz. Model rasm va tool calling'ni bilishi shart.",
    },
}

SPEEDS = {"sekin": "Sekin", "ortacha": "O'rtacha", "tez": "Tez"}
THINKING = "O'ylayapti"         # dvigatel shu yozuvni yuborsa, avatar o'ylash harakatiga o'tadi
DEFAULT_HOTKEY = "<ctrl>+<shift>+<space>"


def _adopt_old_folder(path: Path) -> None:
    """Dasturning birinchi versiyasidagi sozlama va kalit yangi papkaga o'tadi."""
    old = path.parent / ".ozim-skydive"
    if path.exists() or not (old / "config.json").exists():
        return
    try:
        old.rename(path)
    except OSError:             # eski dastur ochiq turgan bo'lishi mumkin
        path.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old / "config.json", path / "config.json")


def action_mode_notice(settings: "Settings", lang: str = "uz") -> str:
    """Sinov yoki ko'rsatish rejimi yoqilgan bo'lsa, orolda ko'rinadigan ogohlantirish."""
    from .i18n import tr
    if settings.dry_run:
        return tr("dry_run_on", lang)
    if settings.guide_mode:
        return tr("guide_on", lang)
    return ""


def data_dir() -> Path:
    override = os.environ.get("CONTROLWIN_HOME")
    path = Path(override) if override else Path.home() / ".control-win"
    if not override:
        _adopt_old_folder(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Win", "space": "Space"}


def hotkey_label(hotkey: str) -> str:
    """'<ctrl>+<shift>+k' -> 'Ctrl+Shift+K'"""
    parts = [p.strip("<>") for p in hotkey.split("+")]
    return "+".join(_NAMES.get(p, p.upper() if len(p) < 4 else p.capitalize()) for p in parts)


def hotkey_from_qt(text: str) -> str:
    """Qt yozuvi 'Ctrl+Shift+K' -> pynput yozuvi. Yaroqsiz bo'lsa bo'sh qator."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if not parts:
        return ""
    *modifiers, key = ["cmd" if p == "meta" else p for p in parts]
    function_key = key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 20
    if any(m not in ("ctrl", "alt", "shift", "cmd") for m in modifiers):
        return ""
    if not function_key and not (set(modifiers) & {"ctrl", "alt", "cmd"}):
        return ""               # oddiy harf yozishga xalaqit beradi
    if key != "space" and not function_key and not (len(key) == 1 and key.isascii() and key.isalnum()):
        return ""
    return "+".join([f"<{m}>" for m in modifiers] + [f"<{key}>" if len(key) > 1 else key])


@dataclass
class Settings:
    provider: str = "gemini_live"
    keys: dict = field(default_factory=dict)        # provayder guruhi -> API kalit
    models: dict = field(default_factory=dict)      # provayder -> model nomi (bo'sh = standart)
    base_urls: dict = field(default_factory=dict)   # provayder -> manzil (bo'sh = standart)
    coords: dict = field(default_factory=dict)      # provayder -> "norm" | "pixel"
    fallback: bool = True          # Live limiti tugasa Flash-Lite'ga o'tish
    speed: str = "ortacha"
    voice_reply: bool = True       # javobni ovoz chiqarib o'qish (matn bilan birga)
    headphones: bool = False       # naushnik bo'lsa AI gapirayotganda ham mikrofon ochiq
    voice_name: str = "Kore"
    confirm_risky: bool = True
    dry_run: bool = False          # amallar bajarilmaydi, faqat reja qaytadi
    guide_mode: bool = False       # bosmaydi, faqat joyni ko'rsatadi
    save_log: bool = True
    max_steps: int = 40
    custom_instructions: str = ""
    hotkey: str = DEFAULT_HOTKEY
    background: str = "#ffffff"    # ekrandagi yozuvlar foni va rangi: AI so'rov bilan o'zgartiradi
    text_color: str = "#14161c"
    font_size: int = 14
    avatar_shape: str = "bulut"
    avatar_color: str = "#2a7fff"
    island_x: float = 0.5          # orolning ekran kengligidagi joyi: 0.5 = o'rtada
    island_y: float = 0.0          # orolning ekran balandligidagi joyi: 0 = tepa
    hide_fullscreen: bool = False  # to'liq ekranli video va o'yinda orol yashirinadi
    follow_monitor: bool = True    # orol faol oyna turgan monitorga o'tadi
    follow_rev: int = 2            # 2: eski o'chiq kuzatuv yana yoqiladi
    start_hidden: bool = True      # chaqirilmaguncha orol yashirin, uyqu kabi
    wake_listen: bool = True       # ism aytilganda AI ga ulanmasdan tinglash
    wake_name: str = "Yordamchi"   # shu ism aytilsa buyruq qabul qilinadi
    ui_lang: str = "auto"          # sozlamalar tili: auto, uz, ru, en
    voice_lock: bool = False       # faqat yozib olingan egasining ovozi buyruq beradi
    voice_prints: list = field(default_factory=list)
    camera_follow: bool = True     # avatar kameradagi yuzga qaraydi
    camera_index: int = 0
    island_skin: str = "qora"      # orol qobig'i: qora, oq, shisha, tun
    show_clock: bool = True        # orolda soat vidjeti
    show_equalizer: bool = True    # qo'shiq paytida ekvalayzer

    # --- provayder ma'lumotlari -------------------------------------------------
    @staticmethod
    def key_group(provider: str) -> str:
        return "gemini" if provider.startswith("gemini") else provider

    def preset(self, provider: str | None = None) -> dict:
        name = provider or self.provider
        if name not in PRESETS:
            name = "gemini_live"
        result = dict(PRESETS[name], name=name)
        result["model"] = (self.models.get(name) or result["model"]).strip()
        result["base_url"] = (self.base_urls.get(name) or result["base_url"]).strip().rstrip("/")
        result["coords"] = self.coords.get(name) or result["coords"]
        result["key"] = self.key(name)
        return result

    def key(self, provider: str | None = None) -> str:
        group = self.key_group(provider or self.provider)
        env = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY",
               "openrouter": "OPENROUTER_API_KEY"}.get(group, "")
        return (self.keys.get(group) or (os.environ.get(env, "") if env else "")).strip()

    def ready(self) -> bool:
        preset = self.preset()
        local = preset["base_url"].startswith(("http://localhost", "http://127.0.0.1"))
        return bool(preset["model"]) and (bool(preset["key"]) or local)

    # --- saqlash ----------------------------------------------------------------
    @classmethod
    def load(cls) -> "Settings":
        path = data_dir() / "config.json"
        from . import vault
        if not path.exists():
            settings = cls()
            settings.keys = vault.load_all()
            return settings
        try:
            raw = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            path.replace(path.with_suffix(".buzilgan.json"))
            settings = cls()
            settings.keys = vault.load_all()
            return settings
        if raw.get("background") == "#14161c" and raw.get("text_color") == "#f4f5f7":
            del raw["background"], raw["text_color"]        # birinchi versiyaning standart ranglari
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in raw.items() if k in known})
        stored = vault.load_all()
        leaked = {k: v for k, v in (settings.keys or {}).items() if v}
        if leaked:
            stored.update(leaked)
            vault.save_all(stored)
            settings.keys = stored
            settings.save()
        elif stored:
            settings.keys = stored
        if settings.provider not in PRESETS:
            settings.provider = "gemini_live"
        if settings.speed not in SPEEDS:
            settings.speed = "ortacha"
        if settings.ui_lang not in ("auto", "uz", "ru", "en"):
            settings.ui_lang = "auto"
        if int(raw.get("follow_rev") or 0) < 2:
            settings.follow_monitor = True
            settings.follow_rev = 2
        if settings.island_skin not in ("qora", "oq", "shisha", "tun"):
            settings.island_skin = "qora"
        return settings

    def save(self) -> None:
        from . import vault
        vault.save_all(self.keys or {})
        path = data_dir() / "config.json"
        tmp = path.with_suffix(".tmp")
        payload = asdict(self)
        payload["keys"] = {}
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(path)
