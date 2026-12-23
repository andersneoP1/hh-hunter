import shutil
import sqlite3
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices

from ..database import VERSION
from ..models import DEMO, LIVE, SEMI, TEST, UNKNOWN
from ..services.pipeline import Progress
from .forms import Form
from .library import run_hh
from .login import Login
from .widgets import ask, box, btn, label, row


def restore(db, file):
    source = sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)
    try:
        version = source.execute("PRAGMA user_version").fetchone()[0]
        if version != VERSION or source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Invalid backup")
        source.execute("PRAGMA trusted_schema=OFF")
        with db.connect() as dest:

            def schema(conn):
                return {
                    row[0]
                    for row in conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL")
                }

            if schema(source) != schema(dest):
                raise ValueError("Incompatible database")
            from ..models import Settings

            Settings.model_validate_json(
                source.execute("SELECT value FROM app_settings WHERE key='settings'").fetchone()[0]
            )
            source.backup(dest)
    finally:
        source.close()


class Options(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = box(self)
        f = self.form = Form(win.s, win)
        layout.addWidget(f)
        f.tab(
            "Основные",
            "Демо — вымышленные вакансии, «Из текста» — ваши. В тестовом режиме отправка отключена.",
        )
        f.add("source", "Источник вакансий").setMaximumWidth(360)
        mode = f.add("mode", "Режим")
        mode.addItem("Автоматический · недоступен")
        mode.model().item(2).setEnabled(False)
        mode.setMaximumWidth(360)
        f.form.addRow(
            label(
                "В полуавтоматическом режиме подтвердите каждый отклик в карточке. Для отправки через API Anything нужны вход и резюме с HH.ru.",
                "muted",
                True,
            )
        )
        f.section("Внешний вид и мастер настройки")
        f.add("theme", "Тема").setMaximumWidth(360)
        f.form.addRow("Настройка", row(btn("Открыть мастер", win.wizard), None))
        f.tab(
            "HH.ru · API Anything",
            "Для поиска через API Anything нужен Node.js 22.13+. Среда установится при первом подключении.",
        )
        f.form.addRow(
            "Подключение",
            row(
                btn("Войти в браузере", self.login, "primary", "open"),
                btn("Проверить доступ", self.me),
                None,
            ),
        )
        f.form.addRow(
            "Данные HH.ru",
            row(
                btn("Загрузить справочники", self.refs), btn("Сверить историю", self.history), None
            ),
        )
        f.form.addRow("", row(btn("Отключить источник HH.ru", self.logout, "danger"), None))
        f.form.addRow(
            label(
                "Резюме, история и отклики используют сессию сайта. При неизвестном результате повторная отправка заблокирована до сверки.",
                "muted",
                True,
            )
        )
        f.tab("Дополнительно")
        f.section(
            "Лимиты и расписание",
            "Учитываются отправки из очереди, в том числе с неизвестным результатом. На сайте лимиты приложения не действуют.",
        )
        for k, t in [
            ("run_limit", "За запуск"),
            ("daily_limit", "В сутки"),
            ("interval", "Интервал запросов к HH.ru, с"),
            ("repeat", "Повтор поиска, мин (0 — нет)"),
            ("start_hour", "Начало работы, час"),
            ("end_hour", "Окончание, час"),
            ("max_errors", "Ошибок подряд до остановки"),
        ]:
            f.add(k, t).setMaximumWidth(240)
        f.form.addRow(
            label(
                "Повторы на HH.ru действуют с первого запуска до «Стоп» или выхода. Время местное. Лимиты профиля и работодателей — в фильтрах.",
                "muted",
                True,
            )
        )
        f.section(
            "Исключения",
            "Для текущего источника. После разблокировки повторите анализ.",
        )
        blocked = win.db.blocked(win.s.source)
        names = {}
        for job in win.db.jobs(win.s.source):
            v = job["v"]
            names["Компания", v.employer_key] = v.company
            names["Вакансия", v.id] = v.title
        self.list = W.QListWidget()
        for kind, code in sorted(blocked):
            w = W.QListWidgetItem(f"{kind}   ·   {names.get((kind, code), '')}   ·   {code}")
            w.setData(Qt.UserRole, (kind, code))
            self.list.addItem(w)
        f.form.addRow(self.list)
        f.form.addRow(row(btn("Разблокировать выбранное", self.unblock), None))
        f.section(
            "Данные и резервные копии",
            "База, экспорт и копии хранятся локально. Сессия сайта хранится отдельно в data/api-anything и в резервную копию базы не входит.",
        )
        f.form.addRow("Файлы", row(btn("Папка приложения", lambda: win.open(win.root)), None))
        f.form.addRow(
            "Резервная копия",
            row(
                btn("Создать копию", self.backup), btn("Восстановить из копии", self.restore), None
            ),
        )
        f.section("Удаление локальных данных")
        f.form.addRow(row(btn("Удалить локальные данные", self.wipe, "danger"), None))
        f.section("О приложении")
        f.form.addRow(
            "Версии",
            row(
                btn(
                    "Релизы на GitHub",
                    lambda: QDesktopServices.openUrl(
                        QUrl("https://github.com/andersneoP1/hh-hunter/releases")
                    ),
                    "link",
                    "open",
                ),
                None,
            ),
        )
        layout.addLayout(row(btn("Сохранить настройки", self.save, "primary"), None))

    def save(self):
        if not self.win.idle() or not (s := self.form.read()):
            return
        if s.mode == SEMI and s.source != LIVE:
            self.form.fail("Демо и локальная коллекция доступны только в тестовом режиме")
            return
        if s.start_hour == s.end_hour:
            self.form.fail("Задайте разные часы начала и окончания")
            return
        self.win.next_run = None
        self.win.latest = Progress("Готов к поиску")
        self.win.save_settings(**self.form.values())
        self.win.shell()
        self.win.note("Настройки сохранены")

    def login(self):
        if self.win.idle():
            Login(self.win).exec()

    def me(self):
        run_hh(
            self.win,
            "Проверка HH.ru",
            "check_search",
            lambda user: self.win.note("API Anything · Локальный сервер подключён · " + user["version"]),
        )

    def refs(self):
        def done(data):
            self.win.db.put("dictionaries", data)
            self.win.note("Загружены форматы, опыт, занятость, график и регионы")

        run_hh(self.win, "Справочники HH.ru", "dictionaries", done)

    def history(self):
        def done(items):
            for vid, state in items:
                status = {
                    "invitation": "Приглашение",
                    "discard": "Отказ",
                    "response": "Отклик на HH.ru",
                }.get(state, UNKNOWN)
                self.win.db.sync_reply(vid, status)
            self.win.note(f"Получено записей · {len(items)}. Совпадения отражены в истории")

        run_hh(self.win, "Сверка истории", "history", done)

    def logout(self):
        if self.win.idle() and ask(
            self,
            "Отключить источник HH.ru? Сессия сайта останется в API Anything. Поиск остановится.",
        ):
            self.win.next_run = None
            self.win.hh_status = "Нет входа"
            self.win.save_settings(mode=TEST, source=DEMO)
            self.win.go(11)

    def unblock(self):
        item = self.list.currentItem()
        if item and self.win.idle():
            self.win.db.unblock(self.win.s.source, *item.data(Qt.UserRole))
            self.list.takeItem(self.list.currentRow())

    def backup(self):
        self.win.work(
            "Резервное копирование",
            lambda c, e: self.win.db.backup(self.win.root / "backups"),
            lambda path: self.win.note("Копия сохранена в backups · " + path.name),
        )

    def restore(self):
        if not self.win.idle():
            return
        file = W.QFileDialog.getOpenFileName(
            self, "Восстановить свою базу", str(self.win.root / "backups"), "Копия (*.sqlite)"
        )[0]
        if not file or not ask(
            self,
            "Восстановить собственную копию? Текущее состояние будет сохранено отдельно. Проверьте историю на HH.ru перед новым откликом. Программа закроется.",
        ):
            return
        self.win.next_run = None

        def task(c, e):
            self.win.db.backup(self.win.root / "backups")
            restore(self.win.db, Path(file))
            self.win.db.save(self.win.db.settings().model_copy(update={"mode": TEST, "repeat": 0}))

        self.win.work("Восстановление", task, lambda _: self.win.close())

    def wipe(self):
        if not self.win.idle() or not ask(
            self,
            "Удалить базу, ключи входа, логи и резервные копии приложения без возможности отмены? Файлы экспорта останутся. Приложение закроется.",
        ):
            return
        self.win.logfile.close()
        root = self.win.root.resolve()
        try:
            target = root / "data" / "api-anything"
            if target.exists():
                if target.is_symlink() or target.resolve() != root / "data" / "api-anything":
                    raise OSError("Unexpected session directory")
                shutil.rmtree(target)
            for folder, pattern in (
                ("data", "hunter.sqlite*"),
                ("data", "auth.bin*"),
                ("logs", "hunter.log*"),
                ("backups", "HHHunter-*.sqlite"),
            ):
                for file in (root / folder).glob(pattern):
                    if file.resolve().parent == root / folder and file.is_file():
                        file.unlink()
        except OSError:
            W.QMessageBox.warning(
                self, "HH Hunter", "Часть файлов занята. Проверьте папку приложения после выхода."
            )
        self.win.close()
