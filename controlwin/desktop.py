"""Faol oyna, ekrandagi tugmalar ro'yxati (Windows), ilova va sayt ochish."""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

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
                    item = (role, name, rect.xcenter(), rect.ycenter())
                    if item not in found:
                        found.append(item)
                waiting.append(child)
                if time.monotonic() > end:
                    break
        return found[:limit]
    return _automation.run(collect, [], budget + 0.5)


_BROWSER_EXE = re.compile(
    r"^(chrome|msedge|firefox|opera|brave|vivaldi|browser)\.exe$", re.I)
_BROWSER_TITLE = re.compile(r"brauzer|browser|chrome|edge|firefox|opera|youtube", re.I)


def browser_hwnd() -> int:
    """Ochiq brauzer oynasi. Avval faol brauzer, keyin birinchi ko'ringani."""
    if not IS_WIN:
        return 0
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        active = foreground_handle()
        found = {"active": 0, "any": 0}

        def info(hwnd):
            if not user32.IsWindowVisible(hwnd):
                return ""
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = _exe_name_win(kernel32, pid.value)
            wanted = os.path.basename(default_browser_exe()).lower()
            if wanted:
                if exe.lower() == wanted:
                    return title.value
                return ""
            if _BROWSER_EXE.match(exe) and (exe.lower() != "browser.exe" or _BROWSER_TITLE.search(title.value)):
                return title.value
            return ""

        if active and info(active):
            return active

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _lparam):
            if info(hwnd) and not found["any"]:
                found["any"] = int(hwnd)
                return False
            return True

        user32.EnumWindows(visit, 0)
        return found["any"]
    except Exception:
        return 0


def _exe_name_win(kernel32, pid: int) -> str:
    import ctypes
    from ctypes import wintypes
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    handle = wintypes.HANDLE(handle)
    buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    name = ""
    if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
        name = os.path.basename(buf.value)
    kernel32.CloseHandle(handle)
    return name


def browser_tabs(limit: int = 20, budget: float = 1.0) -> list[tuple[str, int, int]]:
    """Brauzer tablari: (nom, markaz_x, markaz_y). 45 talik umumiy ro'yxatga sig'masa ham olinadi."""
    def collect(auto):
        found: list[tuple[str, int, int]] = []
        seen: set[tuple[str, int, int]] = set()
        end = time.monotonic() + budget
        hwnd = browser_hwnd()
        if not hwnd:
            return found
        root = auto.ControlFromHandle(hwnd)
        if root is None:
            return found
        top = root.BoundingRectangle.top
        waiting = [root]
        while waiting and len(found) < limit and time.monotonic() < end:
            for child in waiting.pop(0).GetChildren():
                rect = child.BoundingRectangle
                if rect.width() <= 2 or rect.height() <= 2 or child.IsOffscreen:
                    waiting.append(child)
                    continue
                # YouTube sahifasidagi "Hammasi / Aloqador" ham TabItem: faqat brauzer tasmasi.
                if child.ControlTypeName == "TabItemControl" and rect.ycenter() <= top + 80:
                    name = _clean(child.Name, 80)
                    item = (name, rect.xcenter(), rect.ycenter())
                    if name and item not in seen:
                        seen.add(item)
                        found.append(item)
                waiting.append(child)
                if time.monotonic() > end:
                    break
        return found
    return _automation.run(collect, [], budget + 0.5)


def element_at(px: int, py: int) -> str:
    """Nuqtadagi elementning haqiqiy nomi: AI noto'g'ri tasvirlasa ham himoya "Yuborish"ni taniydi."""
    def find(auto):
        control = auto.ControlFromPoint(px, py)
        return _clean(control.Name, 80) if control else ""
    return _automation.run(find, "", 0.6)


def _exe_from_command(command: str) -> str:
    text = (command or "").strip()
    if text.startswith('"'):
        end = text.find('"', 1)
        return text[1:end] if end > 1 else ""
    return text.split(" ")[0]


def default_browser_exe() -> str:
    """Windows'da https uchun tanlangan brauzer. Topilmasa bo'sh."""
    if not IS_WIN:
        return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as key:
            progid = winreg.QueryValueEx(key, "ProgId")[0]
    except OSError:
        return ""
    command = _open_command(str(progid))
    path = _exe_from_command(command)
    return path if path and os.path.isfile(path) else ""


def _open_command(progid: str) -> str:
    import winreg
    names = [progid]
    if "." in progid:
        names.append(progid.split(".", 1)[0])
    keys = (
        winreg.HKEY_CURRENT_USER,
        winreg.HKEY_CLASSES_ROOT,
        winreg.HKEY_LOCAL_MACHINE,
    )
    prefixes = ("", r"Software\Classes\\")
    for name in names:
        for root in keys:
            for prefix in prefixes:
                if root != winreg.HKEY_CURRENT_USER and prefix:
                    continue
                try:
                    with winreg.OpenKey(root, prefix + name + r"\shell\open\command") as key:
                        return str(winreg.QueryValueEx(key, "")[0])
                except OSError:
                    continue
    return ""


_APP_ALIASES = {
    "telegram": "Telegram", "telega": "Telegram", "tg": "Telegram", "телеграм": "Telegram",
    "chrome": "Google Chrome", "google chrome": "Google Chrome",
    "edge": "Microsoft Edge", "yandex": "Yandex", "браузер": "Yandex", "brauzer": "Yandex",
    "bloknot": "Notepad", "notepad": "Notepad", "блокнот": "Notepad",
    "calculator": "Calculator", "kalkulyator": "Calculator", "калькулятор": "Calculator",
}
_APP_CACHE: dict[str, str] = {}


def find_app(name: str) -> str:
    """O'rnatilgan ilova: exe yo'li yoki Store AppID. Topilmasa bo'sh."""
    key = (name or "").strip().casefold()
    if not key:
        return ""
    if key in _APP_CACHE:
        return _APP_CACHE[key]
    found = _find_app_uncached(name.strip())
    if found:
        _APP_CACHE[key] = found
    return found


def _find_app_uncached(name: str) -> str:
    label = _APP_ALIASES.get(name.casefold(), name)
    running = _running_app_path(label)
    if running:
        return running
    for candidate in _known_app_paths(label):
        if candidate and os.path.isfile(candidate):
            return candidate
    appid = _start_app_id(label)
    return f"appid:{appid}" if appid else ""


def _known_app_paths(label: str) -> list[str]:
    home = Path.home()
    low = label.casefold()
    paths = []
    if "telegram" in low:
        paths.extend([
            str(home / "AppData/Roaming/Telegram Desktop/Telegram.exe"),
            str(home / "AppData/Local/Telegram Desktop/Telegram.exe"),
            str(home / "AppData/Local/Programs/Telegram Desktop/Telegram.exe"),
        ])
        paths.extend(_windowsapps_exes("Telegram.exe"))
    if "chrome" in low:
        paths.append(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
        paths.append(os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"))
    if "edge" in low:
        paths.append(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    if "yandex" in low:
        paths.append(r"C:\Program Files\Yandex\YandexBrowser\Application\browser.exe")
        paths.append(os.path.expandvars(r"%LOCALAPPDATA%\Yandex\YandexBrowser\Application\browser.exe"))
    if low in ("notepad", "bloknot"):
        paths.append(os.path.expandvars(r"%WINDIR%\System32\notepad.exe"))
    return paths


def _windowsapps_exes(filename: str) -> list[str]:
    root = Path(r"C:\Program Files\WindowsApps")
    found = []
    try:
        for folder in root.glob("*"):
            exe = folder / filename
            if exe.is_file():
                found.append(str(exe))
    except OSError:
        pass
    return found


def _running_app_path(label: str) -> str:
    if not IS_WIN:
        return ""
    wanted = label.casefold()
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        hit = {"path": ""}

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = _exe_name_win(kernel32, pid.value)
            blob = f"{title.value} {exe}".casefold()
            if wanted in blob or ("telegram" in wanted and "telegram" in blob):
                handle = kernel32.OpenProcess(0x1000, False, pid.value)
                if handle:
                    buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                    kernel32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buf, ctypes.byref(size))
                    kernel32.CloseHandle(handle)
                    if buf.value:
                        hit["path"] = buf.value
                        return False
            return True

        user32.EnumWindows(visit, 0)
        return hit["path"]
    except Exception:
        return ""


def _start_app_id(label: str) -> str:
    if not IS_WIN:
        return ""
    flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
             "Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, text=True, timeout=8, creationflags=flags)
        raw = (done.stdout or "").strip()
        if not raw:
            return ""
        data = json.loads(raw)
        rows = data if isinstance(data, list) else [data]
        needle = label.casefold()
        for row in rows:
            title = str(row.get("Name") or "")
            appid = str(row.get("AppID") or "")
            if needle in title.casefold() and appid:
                return appid
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""
    return ""


def focus_app(name: str) -> bool:
    """Ilova ochiq bo'lsa oynasini oldinga chiqaradi."""
    if not IS_WIN:
        return False
    label = _APP_ALIASES.get(name.strip().casefold(), name.strip())
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        found = {"hwnd": 0}
        wanted = label.casefold()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            if not title.value.strip():
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe = _exe_name_win(kernel32, pid.value)
            blob = f"{title.value} {exe}".casefold()
            if wanted in blob or ("telegram" in wanted and "telegram" in blob):
                found["hwnd"] = int(hwnd)
                return False
            return True

        user32.EnumWindows(visit, 0)
        if not found["hwnd"]:
            return False
        force_foreground(found["hwnd"])
        return True
    except Exception:
        return False


def launch_app(name: str) -> bool:
    """Ilovani Start qidiruvisiz ochadi."""
    target = find_app(name)
    if not target:
        return False
    try:
        if target.startswith("appid:"):
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + target[6:]],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        subprocess.Popen(_browser_launch(target), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        try:
            os.startfile(target)  # Store exe ba'zan Popen'ni rad etadi
            return True
        except OSError:
            return False


def _browser_launch(exe: str) -> list[str]:
    """Yangi Chrome yoki Yandex jarayoniga kengaytmani yuklash bayrog'ini qo'shadi."""
    args = [exe]
    if os.path.basename(exe).lower() in ("chrome.exe", "browser.exe", "msedge.exe"):
        from .browser_ext import install_extension
        folder = install_extension()
        if folder.exists():
            args.append(f"--load-extension={folder}")
    return args


def normalize_url(url: str) -> str:
    url = url.strip()
    if "://" not in url and re.match(r"^[\w.-]+\.[a-z]{2,}(/|$)", url, re.I):
        url = "https://" + url
    if not re.match(r"^https?://[^\s]+$", url, re.I):
        raise ValueError("faqat http(s) manzil ochiladi")
    return url


def open_url(url: str, controller=None) -> None:
    """Manzilni faqat standart brauzerda ochadi. Brauzer ochiq bo'lsa joriy tabda o'tadi."""
    url = normalize_url(url)
    hwnd = browser_hwnd() if controller is not None else 0
    if hwnd:
        force_foreground(hwnd)
        controller.sleep(0.18)
        if foreground_handle() == hwnd:
            controller.hotkey("ctrl+l")
            controller.sleep(0.08)
            controller.type_text(url)
            controller.hotkey("enter")
            return
    exe = default_browser_exe()
    if exe:
        args = _browser_launch(exe)
        args.append(url)
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    webbrowser.open(url)


def open_app(name: str, controller) -> None:
    """Ilovani nomi bilan ochadi. Avval o'zi topadi, Start qidiruvi faqat zaxira."""
    name = name.strip()
    if not re.match(r"^[\w .+()'\u2019&-]{1,60}$", name) or name.startswith("-"):
        raise ValueError("ilova nomi noto'g'ri")
    if IS_WIN:
        if focus_app(name) or launch_app(name):
            return
        controller.hotkey("win")            # noma'lum ilova: Start -> nom -> Enter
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
