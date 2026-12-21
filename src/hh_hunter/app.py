import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .config import local_root, prepare
from .ui.main_window import Window


def main():
    smoke = "--smoke" in sys.argv
    app = QApplication([sys.argv[0]])
    app.setApplicationName("HH Hunter")
    app.setStyle("Fusion")
    with tempfile.TemporaryDirectory() as tmp:
        window = Window(prepare(Path(tmp) if smoke else local_root()))
        window.show()
        if smoke:
            QTimer.singleShot(400, window.close)
        return app.exec()
