"""AI chaqira oladigan amallar: tavsifi (schema) va bajarilishi."""
from __future__ import annotations

import json
import threading
from datetime import datetime
from typing import Any, Callable

from . import desktop, guard, observe, tree
from .browser_ext import browser_bridge
from .config import Settings, data_dir
from .control import Controller, Stopped, UserTakeover
from .screen import Mapper, Screen

_X = {"type": "number", "description": "horizontal coordinate"}
_Y = {"type": "number", "description": "vertical coordinate"}
_INTENT = {"type": "string", "description": "What this does and to which exact control, in Uzbek"}
_RISKY = {"type": "boolean", "description": "true if this sends, buys, pays, publishes, deletes or cannot be undone"}
_ZOOM = {"type": "boolean", "description": "true if x,y refer to the last zoom image instead of the full screen"}
_STEP = {
    "type": "object",
    "properties": {
        "tool": {"type": "string", "description": "click, type_text, press_keys, scroll, wait, or another step tool"},
        "args": {
            "type": "object",
            "description": "arguments for that tool",
            "properties": {
                "intent": _INTENT,
                "element": {"type": "integer"},
                "x": _X, "y": _Y, "x2": _X, "y2": _Y,
                "text": {"type": "string"},
                "keys": {"type": "string"},
                "seconds": {"type": "number"},
                "direction": {"type": "string"},
                "amount": {"type": "integer"},
                "name": {"type": "string"},
                "url": {"type": "string"},
                "press_enter": {"type": "boolean"},
                "clear_first": {"type": "boolean"},
                "risky": _RISKY,
            },
        },
        "check": {"type": "string", "description": "text that must appear in the control list after this step"},
    },
    "required": ["tool"],
}


def _tool(name: str, description: str, props: dict, required: list[str]) -> dict:
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": required}}


TOOLS = [
    _tool("click", "Click a numbered control, or a point if no number is given.",
          {"element": {"type": "integer", "description": "number from the latest control list; prefer this over x,y"},
           "x": _X, "y": _Y, "button": {"type": "string", "enum": ["left", "right", "middle"]},
           "count": {"type": "integer", "description": "2 = double click, 3 = select line"},
           "intent": _INTENT, "risky": _RISKY, "in_zoom": _ZOOM}, ["intent"]),
    _tool("type_text", "Type text into the focused field. Click the field first.",
          {"text": {"type": "string"}, "press_enter": {"type": "boolean"},
           "clear_first": {"type": "boolean", "description": "select all and replace existing text"},
           "intent": _INTENT, "risky": _RISKY}, ["text", "intent"]),
    _tool("press_keys", "Press a key or shortcut, e.g. 'ctrl+s', 'enter', 'alt+tab'.",
          {"keys": {"type": "string"}, "intent": _INTENT, "risky": _RISKY}, ["keys", "intent"]),
    _tool("scroll", "Scroll at a point.",
          {"x": _X, "y": _Y, "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
           "amount": {"type": "integer", "description": "wheel notches, 1-20"}}, ["x", "y", "direction"]),
    _tool("drag", "Drag from (x,y) to (x2,y2). Also selects text or draws.",
          {"x": _X, "y": _Y, "x2": _X, "y2": _Y, "intent": _INTENT, "risky": _RISKY},
          ["x", "y", "x2", "y2", "intent"]),
    _tool("move_mouse", "Hover without clicking.", {"x": _X, "y": _Y}, ["x", "y"]),
    _tool("open_app", "Open an installed app by name.",
          {"name": {"type": "string"}, "intent": _INTENT}, ["name", "intent"]),
    _tool("open_url", "Open a web address in the default browser.",
          {"url": {"type": "string"}, "intent": _INTENT}, ["url", "intent"]),
    _tool("page_click", "Click a control inside the web page by its visible text. Prefer this over click when the browser extension is connected.",
          {"text": {"type": "string", "description": "exact visible label, for example Play or the video title"},
           "intent": _INTENT, "risky": _RISKY}, ["text", "intent"]),
    _tool("page_type", "Type into a field on the web page. Prefer this over type_text when the browser extension is connected.",
          {"text": {"type": "string"}, "field": {"type": "string", "description": "field label, empty = first field"},
           "press_enter": {"type": "boolean"}, "intent": _INTENT, "risky": _RISKY}, ["text", "intent"]),
    _tool("page_scroll", "Scroll the web page itself, not the desktop.",
          {"direction": {"type": "string", "enum": ["up", "down"]},
           "amount": {"type": "integer", "description": "1-12"}}, ["direction"]),
    _tool("look", "Take a screenshot when the control list is not enough, for example a canvas, photo, or game.",
          {}, []),
    _tool("zoom", "Get an enlarged picture around a point. Use it before clicking small or dense controls.",
          {"x": _X, "y": _Y}, ["x", "y"]),
    _tool("wait", "Wait for something to load.", {"seconds": {"type": "number"}}, ["seconds"]),
    _tool("annotate", "Draw on top of the screen to show or teach the user something. Does not click.",
          {"shape": {"type": "string", "enum": ["circle", "box", "arrow", "text"]}, "x": _X, "y": _Y,
           "x2": _X, "y2": _Y, "text": {"type": "string", "description": "short label"},
           "seconds": {"type": "number"}}, ["shape", "x", "y"]),
    _tool("clear_annotations", "Remove all drawings.", {}, []),
    _tool("read_file", "Read a file the user sent or named. Use this before answering about that file.",
          {"path": {"type": "string"}, "intent": _INTENT}, ["path", "intent"]),
    _tool("play_music", "Play a song yourself from the user's music files. Empty query stops playback.",
          {"query": {"type": "string", "description": "song or artist name, empty = stop"},
           "intent": _INTENT}, ["query", "intent"]),
    _tool("set_style", "Change how your on-screen text looks when the user asks.",
          {"background": {"type": "string", "description": "#rrggbb"},
           "text_color": {"type": "string", "description": "#rrggbb"},
           "font_size": {"type": "integer"}}, []),
    _tool("say", "Show the user a short message on screen while continuing to work.",
          {"text": {"type": "string"}}, ["text"]),
    _tool("run_plan", "Run several steps in the current window. After a step, check can require text in the control list.",
          {"steps": {"type": "array", "description": "up to 8 steps: tool, args, optional check",
                     "items": _STEP},
           "intent": _INTENT}, ["steps", "intent"]),
    _tool("done", "Finish: the task is complete, impossible, or needs an answer from the user.",
          {"summary": {"type": "string", "description": "short result or question, in Uzbek"}},
          ["summary"]),
]
TOOL_NAMES = {t["name"] for t in TOOLS}
SCREEN_ACTIONS = {"click", "type_text", "press_keys", "scroll", "drag", "open_app", "open_url", "wait",
                   "move_mouse", "page_click", "page_type", "page_scroll"}


class Hooks:
    """UI bilan bog'lanish nuqtalari. Testlarda va dasturda almashtiriladi."""
    status: Callable[[str], None] = staticmethod(lambda text: None)
    message: Callable[[str], None] = staticmethod(lambda text: None)
    annotate: Callable[[dict], None] = staticmethod(lambda item: None)
    clear: Callable[[], None] = staticmethod(lambda: None)
    style: Callable[[dict], None] = staticmethod(lambda values: None)
    clicked: Callable[[], None] = staticmethod(lambda: None)
    make_room: Callable[[int, int], None] = staticmethod(lambda x, y: None)
    # so'rov matni -> True/False; javob kelguncha oqimni ushlab turadi
    confirm: Callable[..., bool] = staticmethod(lambda text, x=None, y=None: False)


class Executor:
    """Bitta amalni xavfsizlik tekshiruvidan o'tkazib bajaradi."""

    def __init__(self, settings: Settings, hooks: Hooks, screen: Screen, controller: Controller):
        self.settings = settings
        self.hooks = hooks
        self.screen = screen
        self.controller = controller
        self.mapper = Mapper()
        self.zoom_image = None
        self.request = ""
        self.controls: list[tree.Control] = []
        self.visible: list[tree.Control] = []
        self.want_screenshot = False
        self._screen_xy: tuple[int, int] | None = None
        self._log_lock = threading.Lock()

    def look(self):
        """Yangi kadr oladi va koordinatalarni unga bog'laydi. Faol oyna qaysi monitorda bo'lsa, o'sha olinadi."""
        self.screen.follow_active()
        self.mapper.frame = self.screen.grab()
        return self.mapper.frame

    def look_marked(self, request: str):
        """Belgilangan joyni kattalashtirib oladi. Belgisi bo'lmasa None."""
        from .select import region_box
        box = region_box(request)
        if not box:
            return None
        left, top, width, height = box
        pad = 10
        return self.screen.grab((left - pad, top - pad, width + 2 * pad, height + 2 * pad), max_side=1024)

    def look_stable(self):
        self.screen.follow_active()
        self.mapper.frame = self.screen.wait_until_stable(cancelled=self.controller.stop.is_set)
        return self.mapper.frame

    def elements_text(self) -> str:
        """Oynalar ro'yxati va tugmalarning aniq joyi. Rasm faqat faol monitorniki."""
        frame = self.mapper.frame
        elements = desktop.ui_elements()
        self.controls = tree.number_controls(elements)
        tabs = desktop.browser_tabs()
        tab_lines = []
        for name, px, py in tabs:
            if frame and frame.left <= px < frame.left + frame.width and frame.top <= py < frame.top + frame.height:
                x, y = self.mapper.to_model(px, py)
                tab_lines.append(f"{name} ({x},{y})")
            else:
                tab_lines.append(name)
        parts = [observe.snapshot(self.screen, tabs=tab_lines)]
        if frame is None:
            return parts[0]
        self.visible = [item for item in self.controls
                        if frame.left <= item.x < frame.left + frame.width
                        and frame.top <= item.y < frame.top + frame.height]
        rows = tree.format_controls(self.visible, self.mapper.to_model)
        if rows:
            parts.append("Controls in the active window. Click by the number, not by guessing coordinates:\n"
                         + "\n".join(rows))
        page = page_hint()
        if page:
            parts.append(page)
        return "\n\n".join(parts)

    def run(self, name: str, args: dict[str, Any] | None) -> dict:
        args = dict(args or {})
        self._screen_xy = None
        if name not in TOOL_NAMES:
            result = {"status": "error", "message": f"unknown tool {name}"}
            self._log(name, args, "", guard.Verdict(guard.ALLOW, ""), result)
            return result
        window = desktop.active_window() if name in SCREEN_ACTIONS else ""
        args.pop("target", None)
        if name == "click" and args.get("element") is not None:
            try:
                self._aim_element(args)
            except (KeyError, ValueError, TypeError) as error:
                result = {"status": "error", "message": str(error)}
                self._log(name, args, window, guard.Verdict(guard.ALLOW, ""), result)
                return result
        if name in ("click", "drag"):
            try:
                if not self.settings.dry_run and not self.settings.guide_mode:
                    self._make_room(name, args)     # orol turgan joyda emas, haqiqiy ilovadagi tugma nomi kerak
                args["target"] = desktop.element_at(*self._screen_point(args))
            except (KeyError, ValueError, TypeError):
                pass        # noto'g'ri koordinata: xabarni _execute qaytaradi
        verdict = guard.check(name, args, window, self.request)
        result: dict
        if verdict.level == guard.BLOCK:
            self.hooks.message(f"Bloklandi: {verdict.reason}")
            result = {"status": "blocked", "message": "Blocked by the safety guard. Do not retry or work around it."}
        elif verdict.level == guard.CONFIRM and self.settings.confirm_risky and not self._ask(verdict.reason, name, args):
            result = {"status": "denied", "message": "The user declined this action. Do not retry it; call done."}
        elif self.settings.dry_run and name in SCREEN_ACTIONS:
            result = {"status": "ok", "dry_run": True,
                      "message": "Dry run: the action was planned and not performed."}
        elif self.settings.guide_mode and name in SCREEN_ACTIONS:
            result = self._guide(name, args)
        else:
            try:
                if name in SCREEN_ACTIONS:
                    self.controller.begin_action()
                    if name in ("click", "scroll", "drag", "move_mouse"):
                        self._make_room(name, args)
                elif self.controller.stop.is_set():
                    raise Stopped
                self.controller.acting = True
                result = self._execute(name, args) or {"status": "ok"}
            except UserTakeover:
                result = {"status": "interrupted", "message": "The user took control of the mouse or keyboard."}
            except Stopped:
                raise
            except (ValueError, KeyError, TypeError, OSError) as error:
                result = {"status": "error", "message": f"{type(error).__name__}: {error}"}
            finally:
                self.controller.acting = False
        self._log(name, args, window, verdict, result)
        return result

    def _aim_element(self, args: dict) -> None:
        """Raqamli tugmani qayta o'qiydi. Nomi o'zgargan bo'lsa bosilmaydi."""
        number = int(args["element"])
        cached = tree.find_control(self.controls, number)
        if cached is None:
            raise ValueError(f"element {number} is not in the latest control list; read the window again")
        fresh = tree.refresh_control(cached, tree.number_controls(desktop.ui_elements()))
        if fresh is None:
            raise ValueError(f'element {number} "{cached.name}" changed or disappeared; read the window again')
        args["x"], args["y"] = self.mapper.to_model(fresh.x, fresh.y)
        args["in_zoom"] = False
        args["target"] = fresh.name
        self._screen_xy = (fresh.x, fresh.y)

    def _screen_point(self, args: dict, kx: str = "x", ky: str = "y") -> tuple[int, int]:
        if kx == "x" and self._screen_xy is not None:
            return self._screen_xy
        return self.mapper.to_screen(args[kx], args[ky], bool(args.get("in_zoom")))

    def _make_room(self, name: str, args: dict) -> None:
        """O'z orolimizni bosib qo'ymaslik uchun u nishon ustidan suriladi."""
        self.hooks.make_room(*self._screen_point(args))
        if name == "drag":
            self.hooks.make_room(*self.mapper.to_screen(args["x2"], args["y2"], bool(args.get("in_zoom"))))

    def _guide(self, name: str, args: dict) -> dict:
        """Bosmasdan nishonni ko'rsatadi."""
        intent = str(args.get("intent") or "").strip()
        if intent:
            self.hooks.message(intent)
        if name in ("click", "move_mouse", "scroll") and ("x" in args or self._screen_xy is not None):
            try:
                x, y = self._screen_point(args)
                self.hooks.annotate({"shape": "circle", "x": x, "y": y,
                                     "text": intent[:120], "seconds": 8})
            except (KeyError, ValueError, TypeError):
                pass
        return {"status": "ok", "guide": True,
                "message": "Guide: the place was shown and the action was not performed."}

    def _ask(self, reason: str, name: str = "", args: dict | None = None) -> bool:
        point = None
        if name in ("click", "scroll", "drag", "move_mouse") and args:
            try:
                point = self._screen_point(args)
            except (KeyError, ValueError, TypeError):
                point = None
        if point:
            approved = self.hooks.confirm(reason, point[0], point[1])
        else:
            approved = self.hooks.confirm(reason)
        # Tasdiqlash uchun foydalanuvchi sichqonchani ishlatadi: bu aralashuv hisoblanmaydi.
        self.controller.settle()
        self.controller.last_human_key = 0.0
        if self.controller.stop.is_set():
            raise Stopped
        return approved

    def _execute(self, name: str, args: dict) -> dict | None:
        c = self.controller
        point = lambda kx="x", ky="y": self._screen_point(args, kx, ky)
        intent = str(args.get("intent") or "").strip()
        if intent:
            self.hooks.status(intent)
        if name == "click":
            count = min(max(int(args.get("count") or 1), 1), 3)
            c.click(*point(), button=args.get("button") or "left", count=count)
            self.hooks.clicked()
        elif name == "type_text":
            if args.get("clear_first"):
                c.hotkey("ctrl+a")
                c.sleep(0.03)
            c.type_text(str(args["text"]))
            if args.get("press_enter"):
                c.hotkey("enter")
        elif name == "press_keys":
            c.hotkey(args["keys"])
        elif name == "scroll":
            amount = min(max(int(args.get("amount") or 5), 1), 20)
            dx, dy = {"up": (0, amount), "down": (0, -amount), "left": (-amount, 0),
                      "right": (amount, 0)}[args["direction"]]
            c.scroll(*point(), dx=dx, dy=dy)
        elif name == "drag":
            c.drag(*point(), *point("x2", "y2"))
        elif name == "move_mouse":
            c.move(*point())
        elif name == "open_app":
            desktop.open_app(str(args["name"]), c)
            c.sleep(0.8)
        elif name == "open_url":
            desktop.open_url(str(args["url"]), c)
            c.sleep(1.0)
        elif name == "page_click":
            return _page("click", {"text": str(args.get("text") or "")})
        elif name == "page_type":
            return _page("type", {"text": str(args.get("text") or ""), "field": str(args.get("field") or ""),
                                  "press_enter": bool(args.get("press_enter"))})
        elif name == "read_file":
            from .files import read_user_file
            return {"status": "ok", "text": read_user_file(str(args.get("path") or ""))}
        elif name == "play_music":
            from .music import find_song, player
            query = str(args.get("query") or "").strip()
            if not query:
                player.stop()
                return {"status": "ok", "stopped": True}
            song = find_song(query)
            if not song:
                return {"status": "error", "message": "No local song matched. Search YouTube with open_url if the user asked to play it."}
            player.play(song)
            return {"status": "ok", "playing": song.stem}
        elif name == "page_scroll":
            amount = min(max(int(args.get("amount") or 3), 1), 12)
            return _page("scroll", {"direction": args.get("direction") or "down", "amount": amount})
        elif name == "run_plan":
            from .plan import run_steps
            return run_steps(self, args.get("steps"))
        elif name == "look":
            self.want_screenshot = True
            return {"status": "ok", "message": "Screenshot attached."}
        elif name == "zoom":
            return self._zoom(*point())
        elif name == "wait":
            seconds = min(max(float(args.get("seconds") or 1), 0.1), 15)
            self.hooks.status(f"Kutilmoqda ({seconds:g} s)")
            c.sleep(seconds)
        elif name == "annotate":
            self._annotate(args)
        elif name == "clear_annotations":
            self.hooks.clear()
        elif name == "set_style":
            self.hooks.style({k: args[k] for k in ("background", "text_color", "font_size") if args.get(k)})
        elif name in ("say", "done"):
            text = str(args.get("text") or args.get("summary") or "").strip()
            if text:
                self.hooks.message(text)
        return None

    def _zoom(self, px: int, py: int) -> dict:
        full = self.mapper.frame
        width, height = max(full.width // 4, 200), max(full.height // 4, 150)
        left = min(max(px - width // 2, full.left), full.left + full.width - width)
        top = min(max(py - height // 2, full.top), full.top + full.height - height)
        self.mapper.zoom = self.screen.grab((left, top, width, height), max_side=1024)
        self.zoom_image = self.mapper.zoom
        return {"status": "ok", "message": "Zoomed image attached. Coordinates inside it need in_zoom=true."}

    def _annotate(self, args: dict) -> None:
        x, y = self.mapper.to_screen(args["x"], args["y"])
        item = {"shape": args.get("shape") or "circle", "x": x, "y": y, "text": str(args.get("text") or "")[:120],
                "seconds": min(max(float(args.get("seconds") or 8), 1), 60)}
        if args.get("x2") is not None and args.get("y2") is not None:
            item["x2"], item["y2"] = self.mapper.to_screen(args["x2"], args["y2"])
        self.hooks.annotate(item)

    def _log(self, name, args, window, verdict, result) -> None:
        """Matnli jurnal: rasm va ovoz hech qachon yozilmaydi, kiritilgan matn faqat uzunligi bilan."""
        if not self.settings.save_log:
            return
        safe = {k: v for k, v in args.items() if k != "text"}
        if name in ("type_text", "page_type"):
            safe["text_length"] = len(str(args.get("text", "")))
        row = {"time": datetime.now().isoformat(timespec="seconds"), "tool": name, "args": safe,
               "window": window, "guard": verdict.level, "result": result.get("status")}
        if result.get("dry_run"):
            row["dry_run"] = True
        if result.get("guide"):
            row["guide"] = True
        with self._log_lock:
            path = data_dir() / "amallar.jsonl"
            if path.exists() and path.stat().st_size > 5_000_000:
                path.replace(path.with_suffix(".eski.jsonl"))
            with path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")


def page_hint() -> str:
    """Kengaytma ulangan bo'lsa, sahifadagi tugmalar ro'yxati."""
    if not browser_bridge.connected:
        return ""
    result = browser_bridge.call("snapshot", {}, timeout=3)
    data = result.get("data") or {}
    items = data.get("items") or []
    if not result.get("ok") or not items:
        return ""
    lines = [f"{item.get('role') or 'control'} \"{item.get('text') or ''}\"" for item in items[:30]]
    return (f"Web page via the browser extension: {data.get('title') or ''} {data.get('url') or ''}. "
            "Use page_click with the exact text, not a guessed coordinate.\n" + "\n".join(lines))


def _page(action: str, payload: dict) -> dict:
    if not browser_bridge.connected:
        return {"status": "error", "message": "Browser extension is not connected. Use the mouse tools."}
    result = browser_bridge.call(action, payload)
    if not result.get("ok"):
        return {"status": "error", "message": result.get("error") or "The page control was not found."}
    data = {k: v for k, v in (result.get("data") or {}).items() if k not in ("ok", "error")}
    return {"status": "ok", **data}

