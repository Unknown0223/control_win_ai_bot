"""Faol oyna, ekrandagi tugmalar ro'yxati (Windows), ilova va sayt ochish."""
from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
IS_LINUX = not (IS_WIN or IS_MAC)
IS_WINE = False
if IS_WIN:
    import ctypes as _ctypes
    IS_WINE = hasattr(_ctypes.windll.ntdll, "wine_get_version")


def _x11_property(window, name: str):
    from Xlib import X
    value = window.get_full_property(_x11_display().get_atom(name), X.AnyPropertyType)
    return value.value if value else None


_DISPLAY = None


def _x11_display():
    global _DISPLAY
    if _DISPLAY is None:
        from Xlib.display import Display
        _DISPLAY = Display()
    return _DISPLAY


def _x11_active() -> int:
    value = _x11_property(_x11_display().screen().root, "_NET_ACTIVE_WINDOW")
    return int(value[0]) if value is not None and len(value) else 0


def _x11_title(handle: int) -> str:
    if not handle:
        return ""
    value = _x11_property(_x11_display().create_resource_object("window", handle), "_NET_WM_NAME")
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value or "")


def foreground_handle() -> int:
    """Hozir faol oyna (macOS'da dastur) identifikatori."""
    try:
        if IS_WIN:
            import ctypes
            from ctypes import wintypes
            ctypes.windll.user32.GetForegroundWindow.restype = wintypes.HWND
            return int(ctypes.windll.user32.GetForegroundWindow() or 0)
        if IS_MAC:
            from AppKit import NSWorkspace
            return int(NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier())
        return _x11_active()
    except Exception:       # faqat qulaylik funksiyasi: aniqlanmasa agentning o'zi oynani bosadi
        return 0


def restore_foreground(handle: int) -> None:
    """Buyruq yuborilgach fokusni oldingi ilovaga qaytaradi, aks holda Ctrl+S orolga ketib qoladi."""
    if not handle:
        return
    try:
        if IS_WIN:
            import ctypes
            from ctypes import wintypes
            ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(handle))
        elif IS_MAC:
            from AppKit import NSRunningApplication
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(handle)
            if app:
                app.activateWithOptions_(2)
        else:
            from Xlib import X, protocol
            display = _x11_display()
            window = display.create_resource_object("window", handle)
            event = protocol.event.ClientMessage(window=window, client_type=display.get_atom("_NET_ACTIVE_WINDOW"),
                                                 data=(32, [2, X.CurrentTime, 0, 0, 0]))
            display.screen().root.send_event(event, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
            display.flush()
    except Exception:
        pass


def force_foreground(window_id: int) -> None:
    """Windows fon dasturiga fokus bermaydi. Bo'sh kiritish hodisasi bu cheklovni qonuniy ochadi."""
    if not IS_WIN:
        return
    try:
        import ctypes
        from ctypes import wintypes
        from pynput._util.win32 import INPUT, SendInput
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        if user32.GetForegroundWindow() == window_id:
            return
        event = INPUT(type=INPUT.MOUSE)
        SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT))
        user32.SetForegroundWindow(wintypes.HWND(window_id))
    except Exception:       # fokus kelmasa ham orol ko'rinadi, uni bosib yozish mumkin
        pass


def hide_from_capture(window_id: int) -> None:
    """O'z oynamiz AI ko'radigan kadrga tushmasin."""
    try:
        if IS_WIN:
            import ctypes
            from ctypes import wintypes
            ctypes.windll.user32.SetWindowDisplayAffinity(wintypes.HWND(window_id), 0x11)
        elif IS_MAC:
            import ctypes
            import objc
            objc.objc_object(c_void_p=ctypes.c_void_p(window_id)).window().setSharingType_(0)
    except Exception:       # eski tizimda qo'llanmaydi: AI'ga orolni e'tiborsiz qoldirish aytilgan
        pass


def set_click_area(window_id: int, area: tuple[int, int, int, int], scale: float) -> None:
    """Linux: oynaning faqat shu qismi bosiladi, qolgani bosishni pastdagi ilovaga o'tkazadi."""
    try:
        from Xlib.ext import shape
        display = _x11_display()
        x, y, width, height = (round(v * scale) for v in area)
        window = display.create_resource_object("window", window_id)
        window.shape_rectangles(shape.SO.Set, shape.SK.Input, 0, 0, 0,
                                [{"x": x, "y": y, "width": width, "height": height}])
        display.flush()
    except Exception:       # Wayland: butun oyna bosiladigan bo'lib qoladi
        pass


def keep_on_top(window_id: int) -> None:
    """Boshqa "doim tepada" oynalar ochilsa ham orol ko'rinib tursin. Fokusga tegmaydi."""
    if IS_WIN:
        import ctypes
        from ctypes import wintypes
        # HWND_TOPMOST; o'lcham, joy va fokus o'zgarmaydi
        ctypes.windll.user32.SetWindowPos(wintypes.HWND(window_id), wintypes.HWND(-1), 0, 0, 0, 0, 0x0213)


def fullscreen_app() -> bool:
    """Faol oyna butun ekranni egallaganmi (video, o'yin, taqdimot). Faqat Windows'da aniqlanadi."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        window = user32.GetForegroundWindow()
        if not window:
            return False
        window = wintypes.HWND(window)
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(window, name, 64)
        if name.value in ("Progman", "WorkerW", "Shell_TrayWnd") or user32.IsZoomed(window):
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(window, ctypes.byref(rect))
        monitor = user32.MonitorFromWindow(window, 2)       # MONITOR_DEFAULTTONEAREST
        info = type("MONITORINFO", (ctypes.Structure,), {"_fields_": [
            ("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]})()
        info.cbSize = ctypes.sizeof(info)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            box = info.rcMonitor
            return rect.left <= box.left and rect.top <= box.top \
                and rect.right >= box.right and rect.bottom >= box.bottom
        return rect.left <= 0 and rect.top <= 0 and rect.right >= user32.GetSystemMetrics(0) \
            and rect.bottom >= user32.GetSystemMetrics(1)
    except Exception:       # yordamchi qulaylik: aniqlanmasa orol ko'rinib turaveradi
        return False


_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def can_autostart() -> bool:
    """Avtomatik ochilish faqat o'rnatilgan .exe uchun."""
    return IS_WIN and bool(getattr(sys, "frozen", False))


def autostart() -> bool:
    if not can_autostart():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN) as key:
            return bool(winreg.QueryValueEx(key, "Control Win")[0])
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    if not can_autostart() or on == autostart():
        return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN) as key:
        if on:
            winreg.SetValueEx(key, "Control Win", 0, winreg.REG_SZ, f'"{sys.executable}" --fon')
        else:
            winreg.DeleteValue(key, "Control Win")


def active_window() -> str:
    """Faol oyna sarlavhasi va dastur nomi. Aniqlab bo'lmasa bo'sh qator."""
    try:
        if IS_WIN:
            import ctypes
            from ctypes import wintypes
            user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
            user32.GetForegroundWindow.restype = wintypes.HWND
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return ""
            hwnd = wintypes.HWND(hwnd)
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            kernel32.OpenProcess.restype = wintypes.HANDLE
            handle = kernel32.OpenProcess(0x1000, False, pid.value)
            exe = ""
            if handle:
                handle = wintypes.HANDLE(handle)
                buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                    exe = os.path.basename(buf.value)
                kernel32.CloseHandle(handle)
            return f"{title.value} [{exe}]" if exe else title.value
        if IS_MAC:
            script = 'tell application "System Events" to get name of first process whose frontmost is true'
            return subprocess.run(["osascript", "-e", script], capture_output=True, text=True,
                                  timeout=2).stdout.strip()
        return _x11_title(_x11_active())
    except Exception:       # oyna aynan shu lahzada yopilgan bo'lishi mumkin
        pass
    return ""


_ROLES = {"ButtonControl": "tugma", "EditControl": "maydon", "HyperlinkControl": "havola",
          "MenuItemControl": "menyu", "TabItemControl": "tab", "ListItemControl": "qator",
          "CheckBoxControl": "belgi", "RadioButtonControl": "tanlov", "ComboBoxControl": "ro'yxat",
          "TreeItemControl": "tugun", "SplitButtonControl": "tugma", "DocumentControl": "hujjat"}


class _Automation:
    """UI Automation doim bitta alohida oqimda ishlaydi.

    Shunda COM obyektlari oqimlar orasida aralashmaydi, qotib qolgan begona ilova esa agentni to'xtatib qo'ymaydi.
    """

    def __init__(self):
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._busy = threading.Event()
        self.broken = False

    def _loop(self) -> None:
        try:
            import uiautomation as auto
            auto.Logger.SetLogFile(os.devnull)      # aks holda joriy papkaga jurnal yozadi
            self._scope = auto.UIAutomationInitializerInThread()     # COM shu oqim yopilguncha ochiq turadi
            auto.GetRootControl()
        except Exception:       # kutubxona yoki COM yo'q: faqat rasm bilan ishlaymiz
            self.broken = True
            auto = None
        while True:
            work, box, done = self._jobs.get()
            try:
                if not self.broken:
                    box.append(work(auto))
            except Exception:   # begona ilova ichidagi istalgan xato
                pass
            finally:
                self._busy.clear()
                done.set()

    def run(self, work, default, timeout: float):
        if not IS_WIN or self.broken or self._busy.is_set():
            return default
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="uia", daemon=True)
            self._thread.start()
        box: list = []
        done = threading.Event()
        self._busy.set()
        self._jobs.put((work, box, done))
        done.wait(timeout)
        return box[0] if box else default


_automation = _Automation()


def warm_up() -> None:
    """Birinchi yuklanish bir necha soniya olishi mumkin, shuning uchun dastur ochilganda boshlanadi."""
    _automation.run(lambda auto: None, None, 0)


def _clean(name: str | None, limit: int) -> str:
    return re.sub(r"\s+", " ", name or "").strip()[:limit]


def ui_elements(limit: int = 45, budget: float = 0.7) -> list[tuple[str, str, int, int]]:
    """Faol oynadagi bosiladigan elementlar: (turi, nomi, markaz_x, markaz_y). Faqat Windows'da."""
    def collect(auto):
        found: list[tuple[str, str, int, int]] = []
        end = time.monotonic() + budget
        root = auto.GetForegroundControl()
        if root is None:
            return found
        area = root.BoundingRectangle
        waiting = [root]
        while waiting and len(found) < limit and time.monotonic() < end:
            for child in waiting.pop(0).GetChildren():
                rect = child.BoundingRectangle
                if rect.width() <= 2 or rect.height() <= 2 or child.IsOffscreen:
                    continue
                if rect.right < area.left or rect.left > area.right or rect.bottom < area.top \
                        or rect.top > area.bottom:
                    continue
                role, name = _ROLES.get(child.ControlTypeName), _clean(child.Name, 50)
                if role and name:
                    found.append((role, name, rect.xcenter(), rect.ycenter()))
                waiting.append(child)
                if time.monotonic() > end:
                    break
        return found[:limit]
    return _automation.run(collect, [], budget + 0.5)


def element_at(px: int, py: int) -> str:
    """Nuqtadagi elementning haqiqiy nomi: AI noto'g'ri tasvirlasa ham himoya "Yuborish"ni taniydi."""
    def find(auto):
        control = auto.ControlFromPoint(px, py)
        return _clean(control.Name, 80) if control else ""
    return _automation.run(find, "", 0.6)


def open_url(url: str) -> None:
    url = url.strip()
    if "://" not in url and re.match(r"^[\w.-]+\.[a-z]{2,}(/|$)", url, re.I):
        url = "https://" + url
    if not re.match(r"^https?://[^\s]+$", url, re.I):
        raise ValueError("faqat http(s) manzil ochiladi")
    webbrowser.open(url)


def open_app(name: str, controller) -> None:
    """Ilovani nomi bilan ochadi. Buyruq qatori ishlatilmaydi, shuning uchun argument berib bo'lmaydi."""
    name = name.strip()
    if not re.match(r"^[\w .+()'\u2019&-]{1,60}$", name) or name.startswith("-"):
        raise ValueError("ilova nomi noto'g'ri")
    if IS_WIN:
        controller.hotkey("win")            # odam kabi: Start -> nom -> Enter
        controller.sleep(0.7)
        controller.type_text(name)
        controller.sleep(0.9)
        controller.hotkey("enter")
    elif IS_MAC:
        done = subprocess.run(["open", "-a", name], capture_output=True, text=True, timeout=10)
        if done.returncode:
            raise ValueError(f"'{name}' topilmadi")
    else:
        path = shutil.which(name) or shutil.which(name.lower())
        if not path:
            raise ValueError(f"'{name}' topilmadi")
        subprocess.Popen([path], start_new_session=True, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
