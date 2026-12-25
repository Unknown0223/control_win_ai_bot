# PyInstaller retsepti: "Control Win.exe" va uning kutubxonalari.
#   python -m PyInstaller --noconfirm exe/control_win.spec
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

here = Path(SPECPATH)

a = Analysis(
    [str(here / "kirish.py")],
    pathex=[str(here.parent)],
    hiddenimports=["pynput.keyboard._win32", "pynput.mouse._win32", "uiautomation", "cv2",
                   "edge_tts", "miniaudio", "pypdf", "gapiring", "onnxruntime", "tokenizers",
                   "huggingface_hub",
                   *collect_submodules("comtypes", filter=lambda name: ".test" not in name),
                   *collect_submodules("gapiring")],
    datas=[(str(here.parent / "controlwin" / "face_detection_yunet_2023mar.onnx"), "controlwin"),
           (str(here.parent / "controlwin" / "browser_extension"), "controlwin/browser_extension"),
           *collect_data_files("gapiring")],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtSvg", "PySide6.QtDBus",
              "PySide6.QtOpenGL", "pytest", "PIL.ImageTk", "PIL.ImageQt", "numpy.f2py", "numpy.testing", "unittest",
              "pydoc", "setuptools", "pip"],
)

# Oddiy oynali dasturga kerak bo'lmagan Qt qismlari: 3D, tarjimalar, SVG, tarmoq.
unused = ("opengl32sw.dll", "qt6network.dll", "qt6svg.dll", "qt6opengl", "qtnetwork.pyd", "/translations/", "/tls/",
          "/networkinformation/", "/generic/", "/iconengines/", "qdirect2d.dll", "qminimal.dll", "qoffscreen.dll",
          "qsvg.dll", "qtiff.dll", "qwebp.dll", "qtga.dll", "qwbmp.dll", "qicns.dll", "qgif.dll",
          "_avif", "_webp", "/tcl", "/tk")
keep = lambda entry: not any(part in "/" + entry[0].replace("\\", "/").lower() for part in unused)
a.binaries = [entry for entry in a.binaries if keep(entry)]
a.datas = [entry for entry in a.datas if keep(entry)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Control Win", console=False, upx=False,
          icon=str(here / "belgi.ico"), version=str(here / "versiya.txt"))
COLLECT(exe, a.binaries, a.datas, name="Control Win", upx=False)
