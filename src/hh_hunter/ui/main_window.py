from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget

from ..config import MODEL


class Window(QMainWindow):
    def __init__(self, root: Path):
        super().__init__()
        self.setWindowTitle("HH Hunter")
        self.resize(820, 510)
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(42, 42, 42, 42)
        self.setStyleSheet(
            "QWidget {background:#12171e;color:#eef6ff;font:16px 'Segoe UI'} QPushButton {background:#1b65ca;padding:10px;border-radius:8px;}"
        )
        layout.addWidget(QLabel("<h1>HH Hunter</h1>Умный поиск работы с локальным ИИ"))
        layout.addWidget(QLabel(f"Тестовый режим   ·   Модель по умолчанию   {MODEL}"))
        layout.addStretch()
        folder = QPushButton("Открыть папку данных")
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(root))))
        layout.addWidget(folder)
