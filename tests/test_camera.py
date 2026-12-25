import time

import numpy as np

from controlwin.camera_gaze import camera_should_run, start, stop


def test_camera_runs_only_while_the_island_can_show_the_gaze():
    assert camera_should_run(camera_follow=True, hidden=False, asleep=False) is True
    assert camera_should_run(camera_follow=True, hidden=True, asleep=False) is False
    assert camera_should_run(camera_follow=True, hidden=False, asleep=True) is False
    assert camera_should_run(camera_follow=False, hidden=False, asleep=False) is False


def test_camera_loop_paces_detection_and_uses_a_small_frame(monkeypatch):
    seen = []

    class FakeCam:
        def isOpened(self):
            return True

        def read(self):
            return True, np.zeros((480, 640, 3), np.uint8)

        def release(self):
            pass

    class FakeCv2:
        CAP_DSHOW = 700
        COLOR_BGR2GRAY = 6

        def VideoCapture(self, index, api=None):
            return FakeCam()

        def cvtColor(self, frame, code):
            return frame[:, :, 0]

        def resize(self, frame, size):
            width, height = size
            return np.zeros((height, width) + frame.shape[2:], frame.dtype)

        def setNumThreads(self, count):
            seen.append(("threads", count))

    def fake_find(frame):
        seen.append(("find", frame.shape[1], frame.shape[0]))
        time.sleep(0.001)
        return None

    monkeypatch.setitem(__import__("sys").modules, "cv2", FakeCv2())
    monkeypatch.setattr("controlwin.camera_gaze.find_face", fake_find)
    start(0)
    time.sleep(0.45)
    stop()
    time.sleep(0.2)
    finds = [item for item in seen if item[0] == "find"]
    assert finds, seen
    assert all(width <= 320 and height <= 240 for _, width, height in finds)
    assert 2 <= len(finds) <= 8
    assert ("threads", 1) in seen
