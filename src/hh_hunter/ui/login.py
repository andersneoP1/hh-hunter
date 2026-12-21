"""Browser OAuth flow. Listen on loopback only, or accept an exact redirect URL."""

from urllib.parse import urlsplit

from PySide6 import QtWidgets as W
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QHostAddress, QTcpServer

from ..api.hh_client import CALLBACK, HHClient, OAuth
from ..api.transport import Problem
from .widgets import box, btn, label, row


class Pending:
    def __init__(self, fields):
        self.data = fields

    def read(self):
        return self.data.copy()

    def write(self, data):
        self.data = data


class Login(W.QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Подключить HH.ru")
        self.resize(690, 560)
        layout = box(self, margin=22, space=14)
        layout.addWidget(label("Вход соискателя через браузер", "brand"))
        layout.addWidget(
            label(
                "Зарегистрируйте личное приложение на dev.hh.ru. Укажите точный Redirect URI из регистрации. Пароль от аккаунта вводится только на сайте HH.ru. Ключи шифруются Windows DPAPI.",
                "muted",
                True,
            )
        )
        layout.addLayout(
            row(
                btn(
                    "Регистрация приложения",
                    lambda: QDesktopServices.openUrl(QUrl("https://dev.hh.ru/admin")),
                    "link",
                    "open",
                ),
                None,
            )
        )
        form = W.QFormLayout()
        form.setSpacing(10)
        layout.addLayout(form)
        self.fields = {}
        for key, title in [
            ("contact", "Контакт разработчика"),
            ("client_id", "Client ID"),
            ("secret", "Client Secret"),
            ("redirect", "Redirect URI"),
        ]:
            w = W.QLineEdit()
            if key == "redirect":
                w.setText(CALLBACK)
            if key == "contact":
                w.setPlaceholderText("E-mail для HH-User-Agent")
            if key == "secret":
                w.setEchoMode(W.QLineEdit.Password)
            self.fields[key] = w
            form.addRow(title, w)
        layout.addWidget(
            btn(
                "Соглашение об оказании услуг по содействию в трудоустройстве (оферта)",
                lambda: QDesktopServices.openUrl(QUrl("https://hh.ru/account/agreement")),
                "link",
                "open",
            )
        )
        self.agree = W.QCheckBox("Я ознакомился с соглашением и принимаю его условия")
        layout.addWidget(self.agree)
        self.launch = btn("Войти в браузере", self.start, "primary", "open")
        layout.addWidget(self.launch)
        self.feedback = label(
            "При локальном Redirect URI приложение примет ответ автоматически.", "muted", True
        )
        layout.addWidget(self.feedback)
        self.location = W.QLineEdit()
        self.location.setEchoMode(W.QLineEdit.Password)
        self.location.setPlaceholderText("Запасной способ — вставьте полный адрес после входа")
        self.submit = btn("Завершить", lambda: self.finish(self.location.text().strip()))
        self.submit.setEnabled(False)
        layout.addLayout(row(self.location, self.submit))
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self.incoming)
        self.finished.connect(lambda _: self.server.close())
        self.oauth = None
        self.waiting = False

    def start(self):
        self.server.close()
        if not self.agree.isChecked():
            self.feedback.setText("Для подключения требуется согласие с офертой")
            return
        fields = {k: w.text().strip() for k, w in self.fields.items()}
        if not all(fields.values()):
            self.feedback.setText("Заполните все поля")
            return
        self.pending = Pending(fields)
        try:
            HHClient(self.pending).close()
            self.oauth = OAuth(fields["client_id"], fields["redirect"])
        except Problem as e:
            self.feedback.setText(str(e))
            return
        target = urlsplit(self.oauth.redirect)
        if target.hostname == "127.0.0.1":
            try:
                if not target.port or not self.server.listen(
                    QHostAddress.SpecialAddress.LocalHost, target.port
                ):
                    self.feedback.setText(
                        "Локальный порт недоступен. Проверьте зарегистрированный Redirect URI"
                    )
                    return
            except ValueError:
                self.feedback.setText("Проверьте порт")
                return
        self.submit.setEnabled(True)
        self.feedback.setText(
            "Разрешите доступ на HH.ru. Если автоматический возврат не сработал, вставьте адрес из браузера ниже."
        )
        if not QDesktopServices.openUrl(QUrl(self.oauth.url)):
            self.feedback.setText("Не удалось запустить системный браузер")

    def incoming(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.setReadBufferSize(16384)
            socket.readyRead.connect(lambda s=socket: self.receive(s))
            socket.disconnected.connect(socket.deleteLater)
            QTimer.singleShot(8000, socket, socket.disconnectFromHost)

    def receive(self, socket):
        if not socket.canReadLine():
            return
        line = bytes(socket.readLine(8192)).decode("ascii", "ignore").split()
        path = line[1] if len(line) == 3 and line[0] == "GET" else ""
        valid = self.oauth and path.split("?")[0] == urlsplit(self.oauth.redirect).path
        socket.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n"
            + "Вернитесь в HH Hunter для проверки входа.".encode()
        )
        socket.disconnectFromHost()
        if valid and not self.waiting:
            self.finish(self.oauth.redirect + "?" + path.partition("?")[2])

    def finish(self, location):
        if not self.oauth or self.waiting or not self.agree.isChecked():
            return
        self.waiting = True
        self.location.clear()
        self.launch.setEnabled(False)
        self.feedback.setText("Проверяем права соискателя…")

        def task(control, emit):
            hh = HHClient(self.pending, self.win.db, control, interval=self.win.s.interval)
            try:
                hh.exchange(self.oauth, location)
                self.win.vault.write(self.pending.data)
            finally:
                hh.close()

        def done(_):
            self.win.hh_status = "Подключено"
            self.win.note("HH.ru подключён. Выберите источник вакансий в настройках")
            self.waiting = False
            self.accept()

        def fail(error):
            self.waiting = False
            self.launch.setEnabled(True)
            self.feedback.setText(error)

        if not self.win.work("Подключение HH.ru", task, done, fail):
            fail("Дождитесь окончания операции")

    def reject(self):
        if not self.waiting:
            super().reject()
