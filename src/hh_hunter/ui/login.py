"""Website session owned by API Anything. No OAuth registration."""

import json

from PySide6 import QtWidgets as W
from PySide6.QtCore import QProcess, QProcessEnvironment

from ..api.anything import runtime_options
from .widgets import box, btn, label


class Login(W.QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Подключить HH.ru")
        self.resize(500, 220)
        body = box(self, margin=18, space=12)
        body.addWidget(label("Вход на HH.ru", "brand"))
        body.addWidget(
            label(
                "Войдите в окне API Anything и закройте его после входа. "
                "Вводите пароль только на сайте HH.ru.",
                "muted",
                True,
            )
        )
        body.addWidget(
            label(
                "Для резюме и истории нужен вход. Искать вакансии можно без него.",
                "muted",
                True,
            )
        )
        self.launch = btn("Войти в браузере", self.start, "primary", "open")
        body.addWidget(self.launch)
        self.feedback = label("", "muted", True)
        body.addWidget(self.feedback)
        self.process = QProcess(self)
        self.process.finished.connect(self.finished_login)
        self.process.errorOccurred.connect(self.process_error)
        self.process.readyReadStandardError.connect(lambda: self.process.readAllStandardError())
        self.output = bytearray()
        self.preparing = False
        self.process.readyReadStandardOutput.connect(self.read_output)

    def read_output(self):
        self.output.extend(bytes(self.process.readAllStandardOutput()))
        del self.output[:-65536]

    def start(self):
        if not self.win.idle() or self.process.state() != QProcess.NotRunning:
            return
        self.launch.setEnabled(False)
        self.preparing = True
        self.feedback.setText("Подготавливаем API Anything…")
        self.win.work(
            "Подготовка API Anything",
            lambda c, e: runtime_options(self.win.root / "data"),
            self.open_login,
            self.prepare_failed,
        )

    def prepare_failed(self, error):
        self.preparing = False
        self.launch.setEnabled(True)
        self.feedback.setText(error)

    def open_login(self, options):
        self.preparing = False
        env = QProcessEnvironment.systemEnvironment()
        for key, value in options["env"].items():
            env.insert(key, value)
        self.process.setProcessEnvironment(env)
        self.launch.setEnabled(False)
        self.output.clear()
        self.feedback.setText("Войдите на HH.ru в открывшемся окне и закройте его после входа.")
        argv = options["command"] + ["login", "hh", "--window"]
        self.win.login_process = self.process
        self.process.start(argv[0], argv[1:])

    def process_error(self, _):
        self.launch.setEnabled(True)
        self.feedback.setText("Не удалось запустить API Anything. Проверьте Node.js и сеть.")

    def finished_login(self, code, _):
        self.read_output()
        self.launch.setEnabled(True)
        result = {}
        for line in self.output.decode("utf-8", "replace").splitlines():
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    result = parsed
            except ValueError:
                pass
        self.output.clear()
        if code == 0 and result.get("ok") and result.get("loggedIn"):
            self.win.hh_status = "Сессия сайта"
            self.feedback.setText("Сессия HH.ru сохранена API Anything на этом компьютере.")
        else:
            self.feedback.setText("Вход не подтверждён. Публичный поиск доступен без входа.")

    def reject(self):
        if not self.preparing and self.process.state() == QProcess.NotRunning:
            super().reject()
        else:
            self.feedback.setText("Завершите вход и закройте окно браузера API Anything.")
