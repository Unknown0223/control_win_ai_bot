"""Sinov nishoni: oddiy oyna. Unga tushgan har bir bosish va harf JSON faylga yoziladi."""
import json
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QCheckBox, QLineEdit, QPushButton, QSlider, QTextEdit, QWidget
from PySide6.QtCore import Qt

out = sys.argv[1]
app = QApplication([])
w = QWidget()
w.setWindowTitle(sys.argv[2] if len(sys.argv) > 2 else "Nishon")
w.setGeometry(120, 260, 700, 420)
state = {"clicks": 0, "double": 0, "saved": 0}
line = QLineEdit(w); line.setGeometry(30, 30, 400, 40)
text = QTextEdit(w); text.setGeometry(30, 90, 400, 200)
text.setPlainText("\n".join(f"qator {i}" for i in range(200)))
button = QPushButton("Yuborish", w); button.setGeometry(470, 30, 180, 40)
box = QCheckBox("Roziman", w); box.setGeometry(470, 100, 180, 30)
slider = QSlider(Qt.Orientation.Horizontal, w); slider.setGeometry(30, 330, 400, 40); slider.setRange(0, 100)


def dump():
    corner = w.mapToGlobal(w.rect().topLeft())
    state.update(origin=[corner.x(), corner.y()], line=line.text(), box=box.isChecked(), scroll=text.verticalScrollBar().value(), slider=slider.value(),
                 selected=line.selectedText())
    tmp = json.dumps(state, ensure_ascii=False)
    open(out, "w", encoding="utf-8").write(tmp)


button.clicked.connect(lambda: state.update(clicks=state["clicks"] + 1))
timer = QTimer(interval=40)
timer.timeout.connect(dump)
timer.start()
w.show()
app.exec()
