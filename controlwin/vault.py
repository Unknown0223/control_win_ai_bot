"""API kalitlar: Windows Credential Manager, test va zaxira uchun fayl."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_PREFIX = "ControlWin/"
_GROUPS = ("gemini", "openai", "openrouter", "custom")


def _home() -> Path:
    from .config import data_dir
    return data_dir()


def _file_path() -> Path:
    return _home() / "kalitlar.json"


def _use_file() -> bool:
    return bool(os.environ.get("CONTROLWIN_HOME")) or sys.platform != "win32"


def put(group: str, secret: str) -> None:
    secret = (secret or "").strip()
    if _use_file() or not _cred_put(group, secret):
        data = _file_read()
        if secret:
            data[group] = secret
        else:
            data.pop(group, None)
        _file_write(data)


def get(group: str) -> str:
    if not _use_file():
        value = _cred_get(group)
        if value:
            return value
    return (_file_read().get(group) or "").strip()


def load_all() -> dict[str, str]:
    found = {}
    for group in _GROUPS:
        value = get(group)
        if value:
            found[group] = value
    if _use_file():
        found.update({k: v for k, v in _file_read().items() if v})
    return found


def save_all(keys: dict) -> None:
    known = set(_GROUPS) | set(keys) | set(_file_read())
    for group in known:
        put(group, str(keys.get(group) or ""))


def _file_read() -> dict[str, str]:
    path = _file_path()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in raw.items() if v} if isinstance(raw, dict) else {}


def _file_write(data: dict[str, str]) -> None:
    path = _file_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    tmp.replace(path)


def _cred_put(group: str, secret: str) -> bool:
    try:
        import ctypes
        if not secret:
            ctypes.windll.advapi32.CredDeleteW(_PREFIX + group, 1, 0)
            return True
        blob = secret.encode("utf-16-le")
        buf = ctypes.create_string_buffer(blob)
        cred = _credential()
        cred.Type = 1
        cred.TargetName = _PREFIX + group
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
        cred.Persist = 2
        cred.UserName = "ControlWin"
        return bool(ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred), 0))
    except Exception:
        return False


def _cred_get(group: str) -> str:
    ptr = None
    try:
        import ctypes
        ptr = ctypes.c_void_p()
        if not ctypes.windll.advapi32.CredReadW(_PREFIX + group, 1, 0, ctypes.byref(ptr)):
            return ""
        cred = ctypes.cast(ptr, ctypes.POINTER(_credential_type())).contents
        size = int(cred.CredentialBlobSize)
        raw = ctypes.string_at(cred.CredentialBlob, size) if size and cred.CredentialBlob else b""
        if not raw:
            return ""
        if size % 2 == 0:
            return raw.decode("utf-16-le").rstrip("\x00")
        return raw.decode("utf-8").rstrip("\x00")
    except Exception:
        return ""
    finally:
        if ptr:
            try:
                import ctypes
                ctypes.windll.advapi32.CredFree(ptr)
            except Exception:
                pass


def _credential():
    return _credential_type()()


def _credential_type():
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]
    return CREDENTIAL
