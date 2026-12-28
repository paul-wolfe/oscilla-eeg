"""Renders oscilla_eeg/assets/icon.svg to icon.png and a multi-size icon.ico.

Run from the project folder:  python tools/make_icon.py
Needs PyQt5 and Pillow.
"""
import os
import sys

from PyQt5 import QtCore, QtGui, QtSvg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "oscilla_eeg", "assets")


def main() -> None:
    app = QtGui.QGuiApplication(sys.argv)  # noqa: F841
    from PIL import Image

    renderer = QtSvg.QSvgRenderer(os.path.join(ASSETS, "icon.svg"))
    img = QtGui.QImage(1024, 1024, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(img)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    big = os.path.join(ASSETS, "icon_1024.png")
    img.save(big)
    im = Image.open(big).convert("RGBA")
    im.resize((512, 512), Image.LANCZOS).save(os.path.join(ASSETS, "icon.png"))
    im.save(os.path.join(ASSETS, "icon.ico"),
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    os.remove(big)
    print("icon.png and icon.ico written to", ASSETS)


if __name__ == "__main__":
    main()
