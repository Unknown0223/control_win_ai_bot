"""Sichqoncha va klaviatura. Foydalanuvchi aralashsa, agent darhol to'xtaydi."""
from __future__ import annotations

import math
import sys
import threading
import time

from pynput import keyboard, mouse

from .config import DEFAULT_HOTKEY

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = not (IS_WIN or IS_MAC)


class UserTakeover(Exception):
    """Foydalanuvchi sichqonchani qimirlatdi yoki yozishni boshladi."""


class Stopped(Exception):
    """Seans to'xtatildi."""


KEY_ALIASES = {
    "control": "ctrl", "ctl": "ctrl", "return": "enter", "escape": "esc", "del": "delete",
    "win": "cmd", "windows": "cmd", "super": "cmd", "meta": "cmd", "command": "cmd",
    "option": "alt", "pgup": "page_up", "pageup": "page_up", "pgdn": "page_down",
    "pagedown": "page_down", "ins": "insert", "spacebar": "space", "bksp": "backspace",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "plus": "+", "minus": "-", "printscreen": "print_screen", "capslock": "caps_lock",
}
MODIFIERS = {"ctrl", "alt", "shift", "cmd"}
_SPEED = {  # (piksel/soniya, eng uzun harakat vaqti, harflar orasidagi tanaffus)
    "sekin": (900, 1.1, 0.03),
    "ortacha": (2600, 0.45, 0.006),
    "tez": (9000, 0.12, 0.0),
}


def normalize_keys(keys) -> list[str]:
    """'Ctrl+Shift+S' yoki ['ctrl','s'] -> ['ctrl','shift','s']"""
    if isinstance(keys, str):
        text = keys.strip()
        if text == "+":
            parts = ["+"]
        else:
            parts = [p for p in text.replace(" + ", "+").replace("++", "+plus").split("+") if p.strip()]
    else:
        parts = [str(k) for k in keys]
    result = []
    for part in parts:
        name = part.strip().lower().replace("-", "_") if len(part.strip()) > 1 else part.strip().lower()
        name = name.removesuffix("_key")
        compact = name.replace("_", "")
        name = KEY_ALIASES.get(name) or KEY_ALIASES.get(compact) or name
        result.append(name)
    if not result:
        raise ValueError("tugma ko'rsatilmagan")
    return result


def resolve_key(name: str):
    special = getattr(keyboard.Key, name, None)
    if special is not None:
        return special
    if len(name) != 1:
        raise ValueError(f"noma'lum tugma: {name}")
    if IS_WIN and name.isascii() and name.isalnum():
        # Kirill yoki o'zbek klaviatura tartibida ham Ctrl+S ishlashi uchun virtual kod beriladi.
        return keyboard.KeyCode.from_vk(ord(name.upper()))
    return keyboard.KeyCode.from_char(name)


def _type_windows(text: str) -> None:
    """Unicode kiritish: klaviatura tili qanday bo'lishidan qat'i nazar matn to'g'ri chiqadi."""
    import ctypes
    from pynput._util.win32 import INPUT, KEYBDINPUT, INPUT_union, SendInput
    data = text.encode("utf-16-le")
    units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
    for flags in (KEYBDINPUT.UNICODE, KEYBDINPUT.UNICODE | KEYBDINPUT.KEYUP):
        for unit in units:
            event = INPUT(type=INPUT.KEYBOARD, value=INPUT_union(
                ki=KEYBDINPUT(wVk=0, wScan=unit, dwFlags=flags)))
            SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))


class X11Typist:
    """Linux (X11) uchun matn kiritish. Klaviaturada yo'q harfga bo'sh tugma vaqtincha ajratiladi.

    pynput bu ishni XSendEvent bilan qiladi: ko'p ilova uni rad etadi va ba'zi harflar almashib qoladi.
    """

    def __init__(self):
        from Xlib import X, XK
        from Xlib.display import Display
        from Xlib.ext import xtest
        self.X, self.XK, self.xtest = X, XK, xtest
        self.display = Display()
        low, high = self.display.display.info.min_keycode, self.display.display.info.max_keycode
        table = self.display.get_keyboard_mapping(low, high - low + 1)
        self.width = len(table[0])
        self.free = [low + i for i, row in enumerate(table) if not any(row)][-6:]
        self.known: dict[int, tuple[int, bool]] = {}
        for column in (1, 0):
            for i, row in enumerate(table):
                if row[column]:
                    self.known[row[column]] = (low + i, column == 1)
        self.shift = self.display.keysym_to_keycode(XK.XK_Shift_L)
        self.borrowed: dict[int, int] = {}

    def _remap(self, code: int, symbol: int) -> None:
        self.display.change_keyboard_mapping(code, [(symbol,) * self.width])
        self.display.sync()
        time.sleep(0.03)        # ilova yangi jadvalni o'qib ulgursin

    def _key(self, code: int, down: bool) -> None:
        self.xtest.fake_input(self.display, self.X.KeyPress if down else self.X.KeyRelease, code)

    def type(self, char: str) -> None:
        number = ord(char)
        symbol = number if number < 0x100 else 0x01000000 | number
        code, shifted = self.known.get(symbol) or (self.borrowed.get(symbol), False)
        if code is None:
            if not self.free:
                raise ValueError("klaviaturada bo'sh tugma yo'q")
            code = self.free.pop(0)
            self.free.append(code)
            self.borrowed = {s: c for s, c in self.borrowed.items() if c != code}
            self._remap(code, symbol)
            self.borrowed[symbol] = code
        if shifted:
            self._key(self.shift, True)
        self._key(code, True)
        self._key(code, False)
        if shifted:
            self._key(self.shift, False)
        self.display.sync()

    def restore(self) -> None:
        """Ajratilgan tugmalarni bo'shatadi."""
        if self.borrowed:
            time.sleep(0.15)
            for code in set(self.borrowed.values()):
                self.display.change_keyboard_mapping(code, [(0,) * self.width])
            self.display.sync()
            self.borrowed = {}


class Controller:
    def __init__(self, speed: str = "ortacha"):
        self.mouse = mouse.Controller()
        self.keyboard = keyboard.Controller()
        self.speed = speed
        self.stop = threading.Event()
        self.takeover = threading.Event()
        self.expected: tuple[int, int] | None = None
        self.last_key_time = 0.0       # agent oxirgi marta tugma bosgan vaqt
        self.last_human_key = 0.0      # odam oxirgi marta yozgan vaqt
        self.last_esc_time = 0.0       # agent oxirgi marta Esc bosgan vaqt
        self.acting = False
        self._busy_keys = False
        self._x11 = None

    # --- foydalanuvchini sezish ------------------------------------------------
    def begin(self) -> None:
        self.takeover.clear()
        self.expected = self._pos()

    def settle(self, still: float = 0.35, limit: float = 2.5) -> None:
        """Odam "Ha" tugmasini bosgach qo'li yana biroz siljiydi: kursor tinchlanguncha kutib, keyin boshlaydi."""
        end, last, since = time.monotonic() + limit, self._pos(), time.monotonic()
        while time.monotonic() < end and time.monotonic() - since < still and not self.stop.is_set():
            time.sleep(0.03)
            position = self._pos()
            if math.dist(position, last) > 1:
                last, since = position, time.monotonic()
        self.begin()

    def begin_action(self) -> None:
        """Har bir amal oldidan. AI o'ylayotganda sichqoncha surilgan bo'lsa, hozir ham qimirlayaptimi - shu muhim."""
        if self.stop.is_set():
            raise Stopped
        self.takeover.clear()
        if time.monotonic() - self.last_human_key < 1.0:
            raise UserTakeover
        position = self._pos()
        if self.expected is not None and math.dist(position, self.expected) > 10:
            time.sleep(0.15)
            if math.dist(self._pos(), position) > 3:
                raise UserTakeover
        self.expected = self._pos()

    def human_input(self) -> None:
        self.last_human_key = time.monotonic()
        if self.acting:
            self.takeover.set()

    def _pos(self) -> tuple[int, int]:
        x, y = self.mouse.position
        return int(x), int(y)

    def user_moved(self, tolerance: int = 10) -> bool:
        if self.expected is None:
            return False
        x, y = self._pos()
        return math.hypot(x - self.expected[0], y - self.expected[1]) > tolerance

    def agent_typing(self) -> bool:
        return self._busy_keys or time.monotonic() - self.last_key_time < 0.25

    def agent_escaped(self) -> bool:
        return time.monotonic() - self.last_esc_time < 0.25

    def check(self) -> None:
        if self.stop.is_set():
            raise Stopped
        if self.takeover.is_set() or self.user_moved():
            self.takeover.set()
            raise UserTakeover

    def sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while True:
            self.check()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.03))

    def sleep_quiet(self, seconds: float) -> None:
        """Amallar orasidagi kichik tanaffus: aralashuvni keyingi amal o'zi tekshiradi."""
        self.stop.wait(seconds)

    # --- sichqoncha --------------------------------------------------------------
    def move(self, x: int, y: int) -> None:
        self.check()
        x0, y0 = self._pos()
        distance = math.hypot(x - x0, y - y0)
        pps, longest, _ = _SPEED[self.speed]
        drift = 0.0
        steps = max(1, int(min(distance / pps, longest) / 0.01))
        for i in range(1, steps + 1):
            t = i / steps
            ease = t * t * (3 - 2 * t)
            target = round(x0 + (x - x0) * ease), round(y0 + (y - y0) * ease)
            self.mouse.position = target
            self.expected = target
            time.sleep(0.01)
            # Hech kim tegmasa kursor aynan qo'yilgan joyda turadi; sekin qo'l harakati ham yig'ilib seziladi.
            shift = math.dist(self._pos(), target)
            drift += shift if shift > 1.5 else 0
            if shift > 28 or drift > 15 and not IS_MAC:
                self.takeover.set()
                raise UserTakeover
            if self.stop.is_set():
                raise Stopped
        self.expected = self._pos()     # tizim chekkada yaxlitlagan bo'lishi mumkin

    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None:
        self.move(x, y)
        self.sleep(0.03)
        target = {"left": mouse.Button.left, "right": mouse.Button.right,
                  "middle": mouse.Button.middle}[button]
        for i in range(count):
            self.mouse.press(target)
            time.sleep(0.02)
            self.mouse.release(target)
            if i + 1 < count:
                time.sleep(0.05)

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self.move(x1, y1)
        self.mouse.press(mouse.Button.left)
        try:
            self.sleep(0.12)
            if self.speed == "tez":     # sudrashda juda tez harakat ilovalarda o'qilmay qoladi
                self.speed = "ortacha"
                try:
                    self.move(x2, y2)
                finally:
                    self.speed = "tez"
            else:
                self.move(x2, y2)
            self.sleep(0.12)
        finally:
            self.mouse.release(mouse.Button.left)

    def scroll(self, x: int, y: int, dx: int = 0, dy: int = 0) -> None:
        self.move(x, y)
        for _ in range(max(abs(dx), abs(dy))):
            self.mouse.scroll((dx > 0) - (dx < 0), (dy > 0) - (dy < 0))
            self.sleep(0.02)

    # --- klaviatura ----------------------------------------------------------------
    def hotkey(self, keys) -> None:
        self.check()
        names = normalize_keys(keys)
        if IS_MAC and "ctrl" in names and len(names) > 1 and "cmd" not in names \
                and names[-1] in {"c", "v", "x", "a", "s", "z", "n", "t", "w", "f", "p", "o"}:
            names = ["cmd" if n == "ctrl" else n for n in names]
        resolved = [resolve_key(n) for n in names]
        if "esc" in names:
            self.last_esc_time = time.monotonic() + 0.1
        pressed = []
        self._busy_keys = True
        try:
            for key in resolved:
                self.keyboard.press(key)
                pressed.append(key)
                time.sleep(0.015)
        finally:
            for key in reversed(pressed):
                self.keyboard.release(key)
            self.last_key_time = time.monotonic()
            self._busy_keys = False

    def type_text(self, text: str) -> None:
        delay = _SPEED[self.speed][2]
        self._busy_keys = True
        try:
            for char in text.replace("\r\n", "\n"):
                self.check()
                if char == "\n":
                    self._tap(keyboard.Key.enter)
                elif char == "\t":
                    self._tap(keyboard.Key.tab)
                elif IS_WIN:
                    _type_windows(char)
                elif IS_LINUX:
                    self._x11 = self._x11 or X11Typist()
                    self._x11.type(char)
                else:
                    self.keyboard.type(char)
                time.sleep(max(delay, 0.002))
        finally:
            if self._x11:
                self._x11.restore()
            self.last_key_time = time.monotonic()
            self._busy_keys = False

    def _tap(self, key) -> None:
        self.keyboard.press(key)
        self.keyboard.release(key)
        time.sleep(0.01)


class HumanWatcher:
    """Esc-Esc to'xtatish, global tugma va foydalanuvchi klaviaturasini kuzatish."""

    def __init__(self, controller: Controller, hotkey: str, on_hotkey, on_stop, on_typing):
        self.controller = controller
        self.on_stop = on_stop
        self.on_typing = on_typing
        self._last_esc = 0.0
        self._down: set = set()
        self.on_hotkey = on_hotkey
        self.set_hotkey(hotkey)
        self.listener = keyboard.Listener(on_press=self._press, on_release=self._release)

    def set_hotkey(self, hotkey: str) -> None:
        try:
            keys = keyboard.HotKey.parse(hotkey)
        except ValueError:
            keys = keyboard.HotKey.parse(DEFAULT_HOTKEY)
        self._combo = keyboard.HotKey(keys, self.on_hotkey)

    def start(self) -> None:
        self.listener.start()

    def close(self) -> None:
        self.listener.stop()

    def _press(self, key, injected: bool = False) -> None:
        repeat = key in self._down
        self._down.add(key)
        if key == keyboard.Key.esc:
            # To'xtatish agent yozayotgan paytda ham ishlashi shart: faqat agentning o'z Esc'i hisobga olinmaydi.
            if not repeat and not self.controller.agent_escaped():
                now = time.monotonic()
                if now - self._last_esc < 0.6:
                    self._last_esc = 0.0
                    self.on_stop()
                else:
                    self._last_esc = now
            return
        # X11 sun'iy tugmani belgilamaydi, shuning uchun u yerda vaqtga qaraladi.
        if injected or IS_LINUX and self.controller.agent_typing():
            return
        self._combo.press(self.listener.canonical(key))
        if not isinstance(key, keyboard.Key) or key in (
                keyboard.Key.enter, keyboard.Key.backspace, keyboard.Key.space):
            self.on_typing()

    def _release(self, key, injected: bool = False) -> None:
        self._down.discard(key)
        if not injected:
            self._combo.release(self.listener.canonical(key))
