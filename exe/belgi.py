"""Dastur belgisini (belgi.ico) va o'rnatuvchining yon rasmini (yon.bmp) avatarning o'zidan chizadi."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from controlwin.style import BLACK, avatar_pixmap

app = QApplication([])
sizes, images = (16, 20, 24, 32, 40, 48, 64, 128, 256), []
for size in sizes:
    picture = avatar_pixmap("bulut", "#2a7fff", size, BLACK, 0.8).toImage().convertToFormat(
        QImage.Format.Format_RGBA8888)
    images.append(Image.frombytes("RGBA", (size, size), bytes(picture.constBits()), "raw", "RGBA",
                                  picture.bytesPerLine(), 1))
images[-1].save(Path(__file__).parent / "belgi.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1])

# O'rnatuvchining yon rasmi (ikki barobar o'lchamda, katta ekranlarda ham tiniq)
side = Image.new("RGB", (328, 628), BLACK if isinstance(BLACK, str) else BLACK.name())
picture = avatar_pixmap("bulut", "#2a7fff", 208).toImage().convertToFormat(QImage.Format.Format_RGBA8888)
avatar = Image.frombytes("RGBA", (208, 208), bytes(picture.constBits()), "raw", "RGBA", picture.bytesPerLine(), 1)
side.paste(avatar, (60, 196), avatar)
side.save(Path(__file__).parent / "yon.bmp")
