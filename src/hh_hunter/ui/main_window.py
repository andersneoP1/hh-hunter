import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QProcess, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from ..database import Store
from ..models import LIVE, Profile, Resume, Settings, Template
from ..services.pipeline import Pipeline, Progress, on_schedule
from .catalog import Catalog
from .forms import Profiles
from .home import Home
from .library import Library, ModelPage
from .reports import Events, Statistics
from .settings import Options
from .style import DARK, LIGHT, icon, sheet
from .widgets import Worker, box, btn, combo, disclosure, glyph, label, line, row, scroll, short
from .wizard import Wizard

PAGES = [
    ("Главная", "home"),
    ("Вакансии", "search"),
    ("Профили", "layers"),
    ("Фильтры", "filter"),
    ("Очередь", "queue"),
    ("Резюме", "resume"),
    ("Письма", "mail"),
    ("Локальный ИИ", "ai"),
    ("История", "history"),
    ("Статистика", "stats"),
    ("Журнал", "log"),
    ("Настройки", "settings"),
]


class Window(W.QMainWindow):
    def __init__(self, root: Path, smoke=False):
        super().__init__()
        self.setWindowTitle("HH Hunter")
        self.setWindowIcon(icon("logo", size=64))
        self.root = root
        self.smoke = smoke
        self.db = Store(root / "data" / "hunter.sqlite")
        self.s = self.db.settings()
        self.logfile = RotatingFileHandler(
            root / "logs" / "hunter.log", maxBytes=256 * 1024, backupCount=3, encoding="utf-8"
        )
        self.logfile.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        self.index = 0
        self.worker = None
        self.login_process = None
        self.page = None
        self.paused = self.quitting = self.wipe = False
        self.latest = Progress("Готов к поиску")
        self.ai_status = "Не проверено"
        self.hh_status = "API Anything · Не проверено"
        self.next_run = None
        self.last_refresh = 0
        self.resize(1190, 740)
        self.setMinimumSize(800, 400)
        screen = self.screen().availableGeometry()
        self.resize(
            min(screen.width() - 30, self.width()), min(screen.height() - 35, self.height())
        )
        self.shell()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.schedule)
        self.timer.start(15000)
        if not smoke and not self.s.onboarded:
            QTimer.singleShot(100, self.wizard)

    def wizard(self):
        if self.idle():
            Wizard(self).exec()
            self.go(0)

    def shell(self):
        self.c = DARK if self.s.theme == "Тёмная" else LIGHT
        self.setStyleSheet(sheet(self.c))
        outer = W.QWidget()
        outer.setObjectName("base")
        self.setCentralWidget(outer)
        layout = box(outer, True, space=0)
        self.extended = []
        self.side = side = W.QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(184)
        sl = box(side, margin=10, space=7)
        sl.addSpacing(3)
        brand = label("HH Hunter", "brand")
        self.extended.append(brand)
        logo = glyph("logo", "", 27)
        logo.setAlignment(Qt.AlignCenter)
        logo.setFixedWidth(42)
        sl.addLayout(row(logo, brand, None, space=4))
        sl.addSpacing(6)
        self.nav = []
        navbody = W.QWidget()
        self.nav_layout = nl = box(navbody, space=3)
        self.more_body = W.QWidget()
        extra = box(self.more_body, space=1)
        self.more = disclosure("Ещё", self.more_body)
        self.more.setAccessibleName("Ещё")
        self.more.setToolTip("Резюме, письма, локальный ИИ, статистика и журнал")
        for i, (name, _sym) in enumerate(PAGES):
            group = extra if i in (5, 6, 7, 9, 10) else nl
            if i in (0, 5, 8):
                if i:
                    group.addSpacing(3)
                group.addWidget(line())
                group.addSpacing(3)
            button = btn("  " + ("Письма" if i == 6 else name), lambda i=i: self.go(i), "nav")
            button.setIconSize(QSize(17, 17))
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.setCheckable(True)
            self.nav.append(button)
            group.addWidget(button)
        nl.addSpacing(4)
        nl.addWidget(self.more)
        nl.addWidget(self.more_body)
        nl.addStretch()
        self.nav_scroll = scroll(navbody)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sl.addWidget(self.nav_scroll, 1)
        sl.addWidget(line())
        self.side_mode = label("", "accent")
        sl.addWidget(self.side_mode)
        self.extended.append(self.side_mode)
        self.model_label = label("HH Hunter  ·  0.1.0", "muted")
        sl.addWidget(self.model_label)
        layout.addWidget(side)
        right = box(space=0)
        layout.addLayout(right, 1)
        head = W.QFrame()
        head.setObjectName("top")
        h = box(head, True, space=12)
        h.setContentsMargins(20, 9, 20, 9)
        self.hh = label()
        self.ai = label()
        self.active_label = label("Профиль", "muted")
        self.active = combo()
        self.active.setMinimumWidth(195)
        self.active.setMaximumWidth(244)
        self.active.currentIndexChanged.connect(self.activate)
        h.addWidget(self.hh)
        h.addWidget(self.ai)
        h.addStretch()
        h.addWidget(self.active_label)
        h.addWidget(self.active)
        right.addWidget(head)
        content = box(space=12)
        content.setContentsMargins(20, 16, 20, 16)
        right.addLayout(content, 1)
        self.title = label("", "title")
        self.run_btn = btn("Запустить поиск", self.start, "primary", "play")
        self.pause_btn = btn("Пауза", self.pause, "", "pause")
        self.stop_btn = btn("Стоп", self.stop, "danger", "stop")
        self.state = label("", "muted")
        content.addLayout(
            row(self.title, None, self.state, self.pause_btn, self.stop_btn, self.run_btn)
        )
        self.message = label("", "badge", True)
        self.message.hide()
        content.addWidget(self.message)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.message.hide)
        self.holder = box()
        content.addLayout(self.holder, 1)
        self.page = None
        self.reload_profiles()
        self.go(self.index)
        self.resize_controls()

    def resize_controls(self):
        expanded = self.width() >= 1080
        self.side.setFixedWidth(184 if expanded else 74)
        for w in self.extended:
            w.setVisible(expanded)
        for i, b in enumerate(self.nav):
            b.setFixedHeight(32 if expanded else 24)
            b.setText("  " + ("Письма" if i == 6 else PAGES[i][0]) if expanded else "")
        self.nav_layout.setSpacing(3 if expanded else 1)
        self.more.setFixedHeight(36 if expanded else 26)
        self.more.setText("  Ещё" if expanded else "")
        self.model_label.setVisible(self.width() >= 1160)
        self.active_label.setVisible(self.width() >= 1060)
        self.state.setVisible(self.width() >= 1210)
        self.title.setStyleSheet("font-size:19px" if self.width() < 1070 else "")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "model_label"):
            self.resize_controls()

    def profile(self):
        return self.db.find(Profile, self.s.active, True)

    def reload_profiles(self):
        profiles = self.db.items(Profile)
        self.active.blockSignals(True)
        self.active.clear()
        for p in profiles:
            self.active.addItem(p.name + ("" if p.enabled else " (выкл.)"), p.id)
        self.active.setCurrentIndex(max(0, self.active.findData(self.s.active)))
        self.active.blockSignals(False)
        if self.active.currentData() != self.s.active:
            self.save_settings(active=self.active.currentData() or "")

    def activate(self):
        if self.active.currentData():
            self.save_settings(active=self.active.currentData())
            self.latest = Progress("Готов к поиску")
            self.go(self.index)

    def save_settings(self, **changes):
        self.s = Settings.model_validate({**self.s.model_dump(), **changes})
        self.db.save(self.s)
        self.status()

    def go(self, index):
        self.index = index
        name = PAGES[index][0]
        if self.more_body.isAncestorOf(self.nav[index]):
            self.more.setChecked(True)
        self.state.setMaximumWidth(0 if index == 0 else 160)
        self.title.setText("Письма" if index == 6 and self.width() < 1150 else name)
        for i, b in enumerate(self.nav):
            b.setChecked(i == index)
            b.setIcon(icon(PAGES[i][1], self.c["accent" if i == index else "muted"]))
        old = self.holder.takeAt(0) if self.holder.count() else None
        if old:
            old.widget().hide()
            old.widget().deleteLater()
        self.page = self.make_page(index)
        self.holder.addWidget(scroll(self.page))
        self.status()

    def make_page(self, index):
        if index in (1, 4, 8):
            return Catalog(self, index)
        if index in (2, 3):
            return Profiles(self, index == 3)
        if index in (5, 6):
            return Library(self, Resume if index == 5 else Template)
        if index == 7:
            return ModelPage(self)
        if index == 11:
            return Options(self)
        if index == 9:
            return Statistics(self)
        if index == 10:
            return Events(self)
        if index == 0:
            return Home(self)
        raise ValueError("Раздел недоступен")

    def status(self):
        for w, name, status in [
            (self.hh, "HH.ru", self.hh_status),
            (self.ai, "ИИ", self.ai_status),
        ]:
            w.setText(f"●  {name}  ·  {status.rsplit(' · ', 1)[-1]}")
            w.setStyleSheet(
                "font-size:12px;color:" + self.c["accent" if status == "Подключено" else "muted"]
            )
        self.side_mode.setText(f"{self.s.source}  ·  {self.s.mode}")
        self.hh.setToolTip(self.hh_status)
        self.ai.setToolTip(self.s.model)
        self.model_label.setToolTip(self.s.model)
        busy = self.worker is not None
        short(self.state, "Пауза" if self.paused else self.latest.stage, 142)
        self.active.setEnabled(not busy)
        for button in self.nav:
            button.setEnabled(not busy or self.stage == "Поиск и анализ")
        self.pause_btn.setEnabled(busy)
        self.pause_btn.setText("Продолжить" if self.paused else "Пауза")
        self.stop_btn.setEnabled(busy or bool(self.next_run))
        self.run_btn.setEnabled(not busy)
        if isinstance(self.page, Home):
            self.page.update_status()

    def note(self, message, error=False):
        self.message.setText(message)
        self.message.setStyleSheet("color:" + self.c["red" if error else "accent"])
        self.message.show()
        self.timeout.start(11000 if error else 5500)

    def log(self, level, event):
        # Only pass fixed diagnostic labels or numeric summaries, never exception or job text.
        self.db.log(level, event)
        self.logfile.emit(logging.LogRecord("hunter", 20, "", 0, f"{level} {event}", (), None))

    def open(self, path):
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def idle(self):
        if self.login_process and self.login_process.state() != QProcess.NotRunning:
            self.note("Сначала завершите вход в окне API Anything.", True)
            return False
        if self.worker:
            self.note("Дождитесь завершения операции или нажмите «Стоп».", True)
            return False
        return True

    def work(self, stage, task, success=None, failed=None):
        if not self.idle():
            return False
        self.latest = Progress(stage)
        self.message.hide()
        self.log("INFO", stage)
        self.last_stage = stage
        self.worker = Worker(task)
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finished)
        self.success = success
        self.failed = failed
        self.stage = stage
        self.worker.start()
        self.status()
        return True

    def progress(self, progress):
        self.latest = progress
        if progress.stage != self.last_stage and progress.stage in (
            "Проверка HH.ru",
            "Проверка Ollama",
            "Поиск вакансий",
            "Только строгие фильтры",
        ):
            self.log(
                "WARNING" if progress.stage == "Только строгие фильтры" else "DEBUG", progress.stage
            )
            self.last_stage = progress.stage
        if progress.stage == "Поиск вакансий" and self.s.source == LIVE:
            self.hh_status = "Подключено"
        if progress.stage == "Анализ ИИ":
            self.ai_status = "Подключено"
        if progress.stage == "Только строгие фильтры":
            self.ai_status = "Недоступно"
            self.note(progress.info, True)
        self.status()
        if time.monotonic() - self.last_refresh > 0.65 and isinstance(self.page, Home):
            self.page.refresh()
            self.last_refresh = time.monotonic()

    def finished(self):
        worker = self.worker
        self.worker = None
        self.paused = False
        worker.deleteLater()
        if self.quitting:
            self.close()
            return
        if worker.cancelled:
            self.latest = Progress(
                "Остановлено", self.latest.done, self.latest.total, "Новые задачи не создаются"
            )
            self.log("WARNING", "Операция остановлена")
        elif worker.error:
            if self.latest.stage == "Проверка HH.ru":
                self.hh_status = "Ошибка"
            elif self.latest.stage == "Проверка Ollama":
                self.ai_status = "Недоступно"
            self.latest = Progress("Ошибка", info=worker.error)
            self.log("ERROR", self.stage + " · Сбой")
            self.note(worker.error, True)
            if self.failed:
                self.failed(worker.error)
        else:
            self.log("SUCCESS", self.stage + " · Завершено")
            if self.latest.stage != "Готово":
                self.latest = Progress("Готово", 1, 1, self.stage)
            if self.success:
                self.success(worker.result)
        self.success = self.failed = None
        self.status()
        if isinstance(self.page, Home):
            self.page.refresh()

    def start(self, profiles=None, selection=None):
        if not self.idle():
            return
        profiles = (
            profiles if profiles is not None else ([self.profile()] if self.profile() else [])
        )
        if not profiles:
            self.note("Сначала создайте профиль поиска", True)
            return
        if profiles and self.index in (2, 3) and selection is None and not self.page.save():
            return
        profiles = [self.db.find(Profile, p.id) or p for p in profiles]
        self.next_run = None

        def search(control, emit):
            return Pipeline(self.db, None, control, emit).run(profiles, selection)

        def done(summary):
            self.note(summary)
            self.log("INFO", summary)
            if self.s.repeat and not selection and self.s.source == LIVE:
                self.next_run = time.time() + self.s.repeat * 60
                self.again = [p.id for p in profiles]
                self.note(summary + f" · Повтор через {self.s.repeat} мин")
            if self.index in (0, 1, 4, 8, 9, 10):
                self.go(self.index)

        self.work("Поиск и анализ", search, done)

    def pause(self):
        if self.worker:
            self.paused = not self.paused
            if self.paused:
                self.worker.control.paused.set()
            else:
                self.worker.control.paused.clear()
            self.status()

    def stop(self):
        self.next_run = None
        if self.worker:
            self.worker.control.stopped.set()
            self.latest.stage = "Остановка…"
            self.paused = False
            self.note("Остановка после текущего запроса. Новые задачи отменены.")
        self.status()

    def schedule(self):
        if (
            self.next_run
            and time.time() >= self.next_run
            and not self.worker
            and on_schedule(self.s)
            and not W.QApplication.activeModalWidget()
        ):
            self.start([p for p in self.db.items(Profile) if p.id in self.again])

    def closeEvent(self, e):
        if self.login_process and self.login_process.state() != QProcess.NotRunning:
            self.note("Завершите вход и закройте окно браузера API Anything.", True)
            e.ignore()
            return
        if self.worker:
            self.quitting = True
            self.stop()
            e.ignore()
            return
        self.timer.stop()
        self.logfile.close()
        super().closeEvent(e)
