"""Monitorlar va ochiq oynalar: AI ga rasm o'rniga arzon matn."""
from __future__ import annotations

import os

from . import desktop


def pick_monitor(monitors: list[dict], x: int, y: int) -> dict:
    """Nuqta qaysi monitorda. Topilmasa asosiy yoki birinchi monitor."""
    for monitor in monitors:
        if monitor["left"] <= x < monitor["left"] + monitor["width"] \
                and monitor["top"] <= y < monitor["top"] + monitor["height"]:
            return monitor
    primary = next((m for m in monitors if m.get("is_primary")), None)
    return primary or monitors[0]


def monitor_index(monitors: list[dict], chosen: dict) -> int:
    for i, monitor in enumerate(monitors, 1):
        if monitor["left"] == chosen["left"] and monitor["top"] == chosen["top"]:
            return i
    return 1


def foreground_center() -> tuple[int, int] | None:
    """Faol oynaning markazi. Aniqlanmasa None: surat asosiy monitorda qoladi."""
    try:
        if desktop.IS_WIN:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = wintypes.HWND
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                return None
            rect = wintypes.RECT()
            if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
                return None
            return (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        if desktop.IS_MAC:
            return None
        handle = desktop.foreground_handle()
        if not handle:
            return None
        window = desktop._x11_display().create_resource_object("window", handle)
        geom = window.get_geometry()
        return geom.x + geom.width // 2, geom.y + geom.height // 2
    except Exception:
        return None


def list_windows(monitors: list[dict], limit: int = 40) -> list[dict]:
    """Ko'rinadigan oynalar: sarlavha, dastur, monitor. Admin shart emas."""
    try:
        if desktop.IS_WIN:
            return _win_windows(monitors, limit)
        title = desktop.active_window()
        if not title:
            return []
        point = foreground_center() or (0, 0)
        chosen = pick_monitor(monitors, *point)
        return [{"title": title, "exe": "", "monitor": monitor_index(monitors, chosen), "active": True}]
    except Exception:
        return []


def _win_windows(monitors: list[dict], limit: int) -> list[dict]:
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    found: list[dict] = []
    active = desktop.foreground_handle()
    GWL_EXSTYLE, WS_EX_TOOLWINDOW = -20, 0x00000080

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _lparam):
        if len(found) >= limit or not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        if not title.value.strip():
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if rect.right - rect.left < 40 or rect.bottom - rect.top < 40:
            return True
        cx, cy = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = _exe_name(kernel32, pid.value)
        found.append({
            "title": title.value.strip()[:80],
            "exe": exe,
            "monitor": monitor_index(monitors, pick_monitor(monitors, cx, cy)),
            "active": int(hwnd) == active,
        })
        return True

    user32.EnumWindows(visit, 0)
    return found


def _exe_name(kernel32, pid: int) -> str:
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


def desktop_report(monitors: list[dict], windows: list[dict], active_monitor: int,
                   tabs: list[str] | None = None) -> str:
    """Bitta xabar: barcha monitorlar va ochiq oynalar. Rasm emas, limit yemaydi."""
    lines = [f"{len(monitors)} monitors, active monitor: {active_monitor}."]
    for i, monitor in enumerate(monitors, 1):
        mark = " primary" if monitor.get("is_primary") else ""
        lines.append(f"Monitor {i}{mark}: {monitor['width']}x{monitor['height']} "
                     f"at ({monitor['left']},{monitor['top']}).")
    if windows:
        lines.append("Open windows:")
        for window in windows:
            flag = " [active]" if window.get("active") else ""
            exe = f" [{window['exe']}]" if window.get("exe") else ""
            lines.append(f"- monitor {window['monitor']}: {window['title']}{exe}{flag}")
    else:
        lines.append("Open windows: none listed.")
    if tabs:
        lines.append("Browser tabs:")
        for title in tabs:
            lines.append(f"- tab: {title}")
    lines.append("The screenshot is only the active monitor. If a window opened on another "
                 "monitor, it is in this list: do not open it again.")
    return "\n".join(lines)


def snapshot(screen, tabs: list[str] | None = None) -> str:
    monitors = screen.all_monitors()
    windows = list_windows(monitors)
    active = monitor_index(monitors, screen.monitor())
    return desktop_report(monitors, windows, active, tabs=tabs)


def attach_screenshot(*, has_controls: bool, asked_look: bool, zoomed: bool, first: bool) -> bool:
    """Rasm: birinchi kadr, zoom, look, yoki daraxt bo'sh bo'lsa."""
    return first or asked_look or zoomed or not has_controls
