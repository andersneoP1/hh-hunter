import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, Qt, QTimer, QTranslator
from PySide6.QtWidgets import QApplication, QMessageBox

from .config import local_root, prepare
from .ui.main_window import Window


def main():
    smoke = "--smoke" in sys.argv
    app = QApplication([sys.argv[0]])
    app.setApplicationName("HH Hunter")
    app.setStyle("Fusion")
    with tempfile.TemporaryDirectory() as tmp:
        translator = QTranslator(app)
        translator.load(
            QLocale("ru_RU"), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        )
        app.installTranslator(translator)
        root = prepare(Path(tmp) if smoke else local_root())
        lock = QLockFile(str(root / "instance.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            QMessageBox.information(
                None, "HH Hunter", "Приложение уже запущено или папка недоступна"
            )
            return 1
        window = Window(root, smoke)
        if smoke:
            from .smoke import verify

            window.setAttribute(Qt.WA_DontShowOnScreen)
            try:
                verify(window, app)
            except Exception:
                window.close()
                lock.unlock()
                if not getattr(sys, "frozen", False):
                    raise
                return 2
            QTimer.singleShot(300, window.close)
        window.show()
        result = app.exec()
        lock.unlock()
        return result
