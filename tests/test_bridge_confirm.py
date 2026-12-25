"""Qt signali tasdiq matni va nishon nuqtasini yo'qotmasin."""
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from controlwin.app import Bridge


def test_bridge_confirm_keeps_the_reason_and_the_target_point():
    app = QApplication.instance() or QApplication([])
    bridge = Bridge(lambda: False)
    seen = []

    def on_question(payload, answer):
        seen.append(payload)
        answer(True)

    bridge.question.connect(on_question)
    result = []

    def ask():
        result.append(bridge.confirm("O'chirish", 60, 30))

    worker = threading.Thread(target=ask)
    worker.start()
    for _ in range(50):
        app.processEvents()
        if result:
            break
        threading.Event().wait(0.02)
    worker.join(2)
    assert result == [True]
    assert seen == [("O'chirish", 60, 30)]
