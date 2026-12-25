"""Veb-kamera: yuz yoki kamera joyi. AI chaqirilmaydi."""
from __future__ import annotations

import threading
import time

import numpy as np

_lock = threading.Lock()
_look = (0.0, -0.35)       # kamera odatda tepada: yuz topilmasa shu tomonga qaraydi
_running = False
_thread: threading.Thread | None = None
_detector = None
_detector_size = (0, 0)
_GAP = 0.10                 # ~10 kadr: yuz uchun yetarli, protsessor tinch
_DETECT = (320, 240)


def _model_path() -> str:
    from pathlib import Path
    here = Path(__file__).resolve().parent
    packed = Path(getattr(__import__("sys"), "_MEIPASS", here)) / "controlwin" / "face_detection_yunet_2023mar.onnx"
    local = here / "face_detection_yunet_2023mar.onnx"
    return str(packed if packed.exists() else local)


def find_face(gray: np.ndarray) -> tuple[int, int, int, int] | None:
    """Kulrang kadrda yuz yoki yorug' bosh joyi: (x, y, w, h)."""
    if gray is None or gray.size == 0:
        return None
    try:
        import cv2
        global _detector, _detector_size
        color = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR) if gray.ndim == 2 else gray
        size = (color.shape[1], color.shape[0])
        if _detector is None:
            _detector = cv2.FaceDetectorYN.create(_model_path(), "", size, 0.5, 0.3, 500)
            _detector_size = size
        elif _detector_size != size:
            _detector.setInputSize(size)
            _detector_size = size
        _ok, faces = _detector.detect(color)
        if faces is not None and len(faces):
            x, y, w, h = max(faces, key=lambda item: item[2] * item[3])[:4]
            return int(x), int(y), int(w), int(h)
    except Exception:
        pass
    plane = gray if gray.ndim == 2 else gray.mean(axis=2)
    mask = plane >= max(80, int(np.percentile(plane, 92)))
    if int(mask.sum()) < 80:
        return None
    ys, xs = np.where(mask)
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    w, h = max(x1 - x0, 1), max(y1 - y0, 1)
    if w * h > plane.size * 0.35:       # butun kadr yorug' bo'lsa, bu yuz emas
        return None
    return x0, y0, w, h


def face_look(box: tuple[int, int, int, int], width: int, height: int) -> tuple[float, float]:
    """Yuz markazi kadrda qayerda: avatar shu tomonga qaraydi."""
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    look_x = (cx / max(width, 1) - 0.5) * 2
    look_y = (cy / max(height, 1) - 0.5) * 2
    return max(-1.0, min(1.0, look_x)), max(-1.0, min(1.0, look_y))


def current_look() -> tuple[float, float]:
    with _lock:
        return _look


def camera_should_run(*, camera_follow: bool, hidden: bool, asleep: bool) -> bool:
    """Yashirin yoki uxlayotgan orol yuzga qaramaydi: kamera bekorga yonmasin."""
    return bool(camera_follow) and not hidden and not asleep


def start(index: int = 0) -> None:
    global _running, _thread
    if _running:
        return
    _running = True
    _thread = threading.Thread(target=_loop, args=(index,), daemon=True, name="kamera")
    _thread.start()


def stop() -> None:
    global _running
    _running = False


def _loop(index: int) -> None:
    global _look
    try:
        import cv2
    except Exception:
        return
    try:
        cv2.setNumThreads(1)
    except Exception:
        pass
    cam = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cam.isOpened():
        cam.release()
        cam = cv2.VideoCapture(index)
    try:
        while _running and cam.isOpened():
            started = time.monotonic()
            ok, frame = cam.read()
            if not ok or frame is None:
                time.sleep(0.2)
                continue
            small = cv2.resize(frame, _DETECT)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            box = find_face(small)
            look = face_look(box, gray.shape[1], gray.shape[0]) if box else (0.0, -0.35)
            with _lock:
                _look = look
            left = _GAP - (time.monotonic() - started)
            if left > 0:
                time.sleep(left)
    finally:
        cam.release()
