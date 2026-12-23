from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices

from ..api.hh_client import HHClient
from ..api.ollama_client import OllamaClient
from ..api.transport import Problem
from ..database import revision
from ..models import (
    LIVE,
    LOCAL,
    MANUAL,
    PENDING,
    PREPARED,
    SEMI,
    SENT,
    SKIP,
    TEST,
    UNKNOWN,
    Profile,
    Prompt,
    Resume,
    Template,
)
from ..services.documents import prepare_letter
from ..services.filters import reject, verdict
from .manual import Paste
from .widgets import ask, box, btn, combo, fill, label, row, selected, table

COLUMNS = [
    "Вакансия",
    "Компания",
    "Зарплата",
    "Город",
    "Формат",
    "Опыт",
    "Опубликовано",
    "ИИ",
    "Статус",
    "Причина",
    "Профиль",
]
OUTCOMES = [UNKNOWN, SENT, "Приглашение", "Отказ", "Отклик на HH.ru"]


def explanation(a):
    if not a:
        return "Нет оценки ИИ. Проверьте вакансию вручную."
    lines = [
        f"Соответствие {a.score} / 100     •     Уверенность модели {a.confidence:.0%}",
        a.summary,
        a.decision_reason,
    ]
    for title, items in [
        ("Совпали навыки", a.matched_skills),
        ("Недостающие навыки", a.missing_skills),
        ("Преимущества", a.advantages),
        ("Риски", a.risks),
        ("Критичные расхождения", a.hard_rejection_reasons),
    ]:
        if items:
            lines.append(title + "\n• " + "\n• ".join(items))
    return "\n\n".join(lines)


def read_only(text):
    w = W.QPlainTextEdit()
    w.setPlainText(text)
    w.setReadOnly(True)
    return w


class Catalog(W.QWidget):
    def __init__(self, win, index):
        super().__init__()
        self.win = win
        self.queue = index == 4
        self.history = index == 8
        self.index = index
        layout = box(self, space=9)
        top = row(label(win.s.source, "badge"))
        self.search = W.QLineEdit()
        self.search.setPlaceholderText("Поиск по вакансиям")
        self.search.setToolTip("Название, компания, город, навык или описание")
        self.search.setClearButtonEnabled(True)
        top.addWidget(self.search, 2)
        self.status = combo()
        self.status.setMinimumWidth(156)
        top.addWidget(self.status)
        self.profile = combo(
            [("Все профили", "")] + [(p.name, p.id) for p in win.db.items(Profile)]
        )
        top.addWidget(self.profile, 1)
        columns = btn("Столбцы")
        menu = W.QMenu(columns)
        for i, col in enumerate(COLUMNS[1:], 1):
            a = menu.addAction(col)
            a.setCheckable(True)
            a.setChecked(i not in win.s.hidden)
            a.toggled.connect(lambda checked, i=i: self.toggle(i, checked))
        columns.setMenu(menu)
        top.addWidget(columns)
        if index == 1:
            top.addWidget(btn("Вставить текст", self.paste, "", "plus"))
        layout.addLayout(top)
        self.t = table(COLUMNS)
        for i, width in enumerate([210, 135, 156, 129, 154, 145, 124, 56, 158, 200, 150]):
            self.t.setColumnWidth(i, width)
            self.t.setColumnHidden(i, i in win.s.hidden and i != 0)
        header = self.t.horizontalHeader()
        # Keep the score and status in sight on narrow windows.
        header.moveSection(header.visualIndex(7), 3)
        header.moveSection(header.visualIndex(8), 4)
        header.setStretchLastSection(True)
        self.t.horizontalHeader().setMinimumSectionSize(54)
        self.t.horizontalHeaderItem(2).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.t.horizontalHeaderItem(7).setTextAlignment(Qt.AlignCenter)
        self.t.setSortingEnabled(True)
        profile = win.profile()
        order = (
            7
            if self.queue or not profile
            else {"Как на сайте": 0, "По зарплате": 2, "По свежести": 6, "По соответствию": 7}[
                profile.sort
            ]
        )
        self.t.sortItems(order, Qt.DescendingOrder)
        self.t.itemDoubleClicked.connect(lambda item: self.details(item.data(Qt.UserRole)))
        self.t.itemSelectionChanged.connect(self.selection)
        self.t.setMinimumHeight(128)
        layout.addWidget(self.t, 1)
        self.summary = label("", "muted", True)
        layout.addWidget(self.summary)
        self.open_btn = btn("Открыть", self.details, "primary", "open")
        self.retry = btn("Анализ", self.again, "", "ai")
        self.remove = btn("Убрать из очереди" if self.queue else "Исключить", self.exclude)
        self.block = btn("В чёрный список", self.block_jobs, "danger")
        self.bulk = btn("Выделить все", self.t.selectAll, "link")
        layout.addLayout(row(self.open_btn, self.retry, self.remove, self.block, None, self.bulk))
        self.search.textChanged.connect(self.apply)
        self.status.currentIndexChanged.connect(self.apply)
        self.profile.currentIndexChanged.connect(self.apply)
        self.reload()

    def paste(self):
        win = self.win
        if not win.idle():
            return
        profile = win.profile()
        if not profile or not profile.enabled:
            win.note("Выберите включённый профиль", True)
            return
        d = Paste(win)
        if not d.exec():
            return
        if any(v.id == d.job.id for v in win.db.local_vacancies()):
            win.note("Вакансия уже добавлена. Откройте её в коллекции «Из текста».", True)
            return
        win.next_run = None
        win.save_settings(source=LOCAL, mode=TEST)
        key = win.db.register(d.job, profile, profile.resume or win.s.default_resume, "local")
        if key:
            win.db.update(key, PENDING)
            win.go(1)
            win.start([profile], [win.db.job(key)])

    def toggle(self, i, checked):
        self.t.setColumnHidden(i, not checked)
        self.win.save_settings(
            hidden=[n for n in range(1, len(COLUMNS)) if self.t.isColumnHidden(n)]
        )

    def reload(self):
        items = self.win.db.jobs(self.win.s.source)
        self.jobs = {
            j["id"]: j
            for j in items
            if (not self.queue or j["queued"]) and (not self.history or j["reply"])
        }
        last = self.status.currentData()
        self.status.blockSignals(True)
        self.status.clear()
        self.status.addItem("Все статусы", "")
        for s in sorted({j["status"] for j in self.jobs.values()}):
            self.status.addItem(s, s)
        self.status.setCurrentIndex(max(0, self.status.findData(last)))
        self.status.blockSignals(False)
        self.apply()

    def apply(self):
        query = self.search.text().lower()
        rows = []
        for key, j in self.jobs.items():
            v = j["v"]
            if self.status.currentData() and self.status.currentData() != j["status"]:
                continue
            if self.profile.currentData() and self.profile.currentData() != j["profile"]:
                continue
            if (
                query
                not in " ".join((v.title, v.company, v.city, *v.skills, v.description)).lower()
            ):
                continue
            rows.append(
                (
                    key,
                    [
                        v.title,
                        v.company,
                        (v.salary, (v.currency, v.pay_period, v.low or v.high or -1)),
                        v.city,
                        ", ".join(v.formats),
                        v.experience,
                        (v.published.strftime("%d.%m.%Y"), v.published.timestamp())
                        if v.published
                        else ("—", 0),
                        (str(j["assessment"].score), j["assessment"].score)
                        if j["assessment"]
                        else ("—", -1),
                        j["status"],
                        j["reason"],
                        j["profile_name"],
                    ],
                )
            )
        self.t.setSortingEnabled(False)
        fill(self.t, rows)
        font = self.t.font()
        font.setWeight(font.Weight.DemiBold)
        for i in range(len(rows)):
            self.t.item(i, 0).setFont(font)
            self.t.item(i, 1).setForeground(QColor(self.win.c["muted"]))
            self.t.item(i, 2).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            score = self.t.item(i, 7)
            score.setTextAlignment(Qt.AlignCenter)
            score.setFont(font)
            if score.text() != "—":
                score.setForeground(QColor(self.win.c["blue"]))
            state = self.t.item(i, 8)
            state.setForeground(
                QColor(
                    self.win.c[
                        "accent"
                        if state.text() in (PREPARED, SENT, "Приглашение")
                        else "warn"
                        if state.text() in (MANUAL, UNKNOWN)
                        else "muted"
                    ]
                )
            )
        self.t.setSortingEnabled(True)
        if rows:
            self.t.selectRow(0)
        self.selection()

    def selection(self):
        keys = selected(self.t)
        job = self.jobs.get(keys[0]) if keys else None
        self.open_btn.setEnabled(bool(job))
        for w in (self.retry, self.remove, self.block):
            w.setEnabled(bool(job) and not self.history)
        msg = "Нет вакансий. Измените фильтры или запустите поиск."
        if self.history:
            msg = "Здесь появятся отмеченные и синхронизированные отклики."
        if self.queue:
            msg = "Очередь пуста. Добавьте вакансию из карточки или дождитесь анализа."
        if job:
            msg = f"Выбрано {len(keys)} из {self.t.rowCount()}   ·   " + (
                job["reason"] or job["v"].title
            )
        self.summary.setText(msg)

    def details(self, key=None):
        keys = selected(self.t)
        if key is None and not keys:
            return
        job = self.win.db.job(key or keys[0])
        if job:
            self.win.db.viewed(job["id"])
            Details(self.win, job).exec()
            if self.win.page is self:
                self.reload()

    def again(self):
        jobs = [self.jobs[k] for k in selected(self.t)]
        self.win.start(
            [p for p in self.win.db.items(Profile) if any(j["profile"] == p.id for j in jobs)], jobs
        )

    def exclude(self):
        if self.win.idle():
            for key in selected(self.t):
                self.win.db.update(key, SKIP, "Исключено вручную", queued=False)
            self.reload()

    def block_jobs(self):
        if self.win.idle() and ask(self, "Исключить выбранные вакансии из будущих поисков?"):
            for key in selected(self.t):
                self.win.db.block(self.win.s.source, "Вакансия", self.jobs[key]["vacancy"])
            self.reload()


class Details(W.QDialog):
    def __init__(self, win, job):
        super().__init__(win)
        self.win = win
        self.job = job
        self.key = job["id"]
        self.v = v = job["v"]
        self.p = win.db.find(Profile, job["profile"])
        self.setWindowTitle("Карточка вакансии")
        self.resize(min(880, win.width() - 36), min(660, win.height() - 32))
        body = box(self, margin=16, space=9)
        heading = row(label(v.title, "brand", True), label(job["status"], "muted"))
        heading.setStretch(0, 1)
        body.addLayout(heading)
        body.addWidget(
            label(
                "   ·   ".join(
                    filter(None, [v.company, v.city, v.salary, ", ".join(v.formats), v.experience])
                ),
                "muted",
                True,
            )
        )
        self.info = label(job["reason"], "", True)
        body.addWidget(self.info)
        tabs = W.QTabWidget()
        desc = "\n\n".join(
            filter(None, [v.description, v.requirement, v.responsibility, ", ".join(v.skills)])
        )
        tabs.addTab(
            read_only(desc or "Нет полного описания. Откройте вакансию на HH.ru."),
            "Описание",
        )
        a = job["assessment"]
        duration = f"   ·   {job['seconds']:.1f} с" if job["seconds"] else ""
        tabs.addTab(read_only(explanation(a)), "Оценка ИИ" + duration)
        r = win.db.find(Resume, job["resume"])
        self.resume = r
        tabs.addTab(
            read_only("\n\n".join(filter(None, r.facts().values())) if r else "Резюме не выбрано"),
            "Резюме",
        )
        self.letter = W.QPlainTextEdit()
        self.letter.setPlainText(job["letter"])
        self.letter.setPlaceholderText("Подготовьте письмо по шаблону или введите текст…")
        self.letter.setReadOnly(bool(job["reply"]))
        tabs.addTab(self.letter, "Письмо")
        self.tabs = tabs
        body.addWidget(tabs)
        body.addWidget(label("Перед отправкой сверьте оценку ИИ и письмо с резюме.", "muted", True))
        link = btn("Открыть на HH.ru", lambda: QDesktopServices.openUrl(QUrl(v.url)), "", "open")
        link.setEnabled(bool(v.url))
        if v.source == LIVE and not v.description:
            tabs.setCornerWidget(btn("Загрузить описание", self.fetch_description, "link"))
        if not v.url:
            link.setToolTip("Тестовые вакансии не опубликованы")
        copy = btn(
            "Копировать письмо",
            lambda: W.QApplication.clipboard().setText(self.letter.toPlainText()),
            "",
            "copy",
        )
        actions = row(link, copy)
        if not job["reply"]:
            actions.addWidget(btn("Подготовить письмо", self.prepare))
            actions.addWidget(btn("Сохранить", self.save))
            actions.addWidget(btn("Анализ", self.again))
        actions.addStretch()
        body.addLayout(actions)
        bottom = row()
        if job["reply"]:
            if job["reply"] == UNKNOWN:
                bottom.addWidget(btn("Отправлено", lambda: self.confirm(SENT), "primary"))
                bottom.addWidget(btn("Не отправлено", lambda: self.confirm(None)))
            else:
                bottom.addWidget(btn("Приглашение", lambda: self.confirm("Приглашение")))
                bottom.addWidget(btn("Отказ", lambda: self.confirm("Отказ")))
        else:
            bottom.addWidget(btn("Исключить", lambda: self.block("Вакансия"), "danger"))
            bottom.addWidget(btn("Скрыть компанию", lambda: self.block("Компания"), "danger"))
            if not job["queued"]:
                bottom.addWidget(btn("В очередь", self.enqueue, "primary", "plus"))
            elif win.s.mode == SEMI and v.source == LIVE:
                bottom.addWidget(btn("Отправить отклик", self.handoff, "primary", "send"))
            else:
                bottom.addWidget(label("Отправка недоступна", "muted"))
        bottom.addStretch()
        bottom.addWidget(btn("Закрыть", self.accept))
        body.addLayout(bottom)

    def fetch_description(self):
        if self.win.worker:
            self.info.setText("Дождитесь завершения операции")
            return

        def read(control, emit):
            hh = HHClient(None, self.win.db, control, interval=self.win.s.interval)
            try:
                fresh = hh.details(self.v)
                self.win.db.details(fresh)
                return fresh
            finally:
                hh.close()

        def ready(fresh):
            if fresh.archived:
                self.info.setText("Вакансия в архиве и удалена из каталога")
                self.v = fresh
                return
            self.v = fresh
            self.job["v"] = fresh
            self.tabs.widget(0).setPlainText(
                "\n\n".join(
                    filter(
                        None,
                        [
                            fresh.description,
                            fresh.requirement,
                            fresh.responsibility,
                            ", ".join(fresh.skills),
                        ],
                    )
                )
            )
            self.tabs.setCurrentIndex(0)
            self.tabs.cornerWidget().hide()

        self.win.work("Загрузка описания", read, ready, self.info.setText)

    def save(self):
        if not self.win.worker:
            self.win.db.update(
                self.key, self.job["status"], self.job["reason"], letter=self.letter.toPlainText()
            )
            self.info.setText("Письмо сохранено локально")
        else:
            self.info.setText("Дождитесь завершения операции")

    def block(self, kind):
        if not self.win.worker and ask(
            self, "Добавить в чёрный список? Снять ограничение можно в настройках."
        ):
            self.win.db.block(
                self.v.source, kind, self.v.id if kind == "Вакансия" else self.v.employer_key
            )
            self.accept()

    def confirm(self, status):
        if ask(self, "Записать этот результат? Проверьте фактический статус на HH.ru."):
            self.win.db.confirm(self.v.id, status)
            self.accept()

    def again(self):
        if self.p and not self.win.worker:
            self.accept()
            self.win.start([self.p], [self.job])
        else:
            self.info.setText("Профиль недоступен или идёт другая операция")

    def prepare(self):
        t = self.win.db.find(Template, self.p.template, True) if self.p else None
        if not t or self.win.worker:
            self.info.setText("Проверьте шаблон и дождитесь завершения операции")
            return
        self.tabs.setCurrentIndex(3)

        def task(control, emit):
            ai = OllamaClient(self.win.s, control) if t.mode == "ИИ" else None
            try:
                return prepare_letter(t, self.v, self.resume, ai)
            finally:
                if ai:
                    ai.close()

        def ready(text):
            self.letter.setPlainText(text)
            self.save()

        self.info.setText("Подготовка письма…")
        self.win.work("Подготовка письма", task, ready, self.info.setText)

    def valid(self):
        if not self.p or not self.p.enabled or self.win.worker:
            raise Problem("Включите профиль и дождитесь завершения операции")
        if self.job["resume"] and not self.resume:
            raise Problem("Резюме недоступно")
        if self.job["resume"] != (self.p.resume or self.win.s.default_resume):
            raise Problem("Резюме изменилось. Повторите анализ")
        prompt = self.win.db.find(Prompt, self.p.prompt, True)
        template = self.win.db.find(Template, self.p.template, True)
        if self.job["revision"] != revision(self.win.s, self.p, self.resume, prompt, template):
            raise Problem("Настройки изменились. Повторите анализ перед добавлением в очередь")
        blocked = self.win.db.blocked(self.v.source)
        if ("Вакансия", self.v.id) in blocked or ("Компания", self.v.employer_key) in blocked:
            raise Problem("Запись в чёрном списке")
        if reason := reject(self.p, self.v):
            raise Problem(reason)
        if self.job["assessment"] and (reason := verdict(self.p, self.v, self.job["assessment"])):
            raise Problem(reason)
        if not self.job["assessment"] and (
            self.p.exclusions or any(x.field == "Балл ИИ" for x in self.p.rules)
        ):
            raise Problem("Для этих правил нужна оценка ИИ")
        if self.v.source == LIVE and not self.v.description:
            raise Problem("Сначала загрузите описание повторным анализом")

    def enqueue(self):
        try:
            self.valid()
            if not self.job["assessment"] and not ask(
                self, "Нет оценки ИИ. Вы проверили вакансию и хотите добавить её вручную?"
            ):
                return
            self.win.db.update(self.key, PREPARED, queued=True, letter=self.letter.toPlainText())
            self.accept()
        except (Problem, ValueError) as e:
            self.info.setText(str(e))

    def handoff(self):
        try:
            self.valid()
            self.win.db.authorize_handoff(self.key)
            resume = self.win.db.find(Resume, self.job["resume"])
            if not resume or not resume.remote_id:
                raise Problem(
                    "Выберите в профиле резюме, загруженное с HH.ru, и повторите подготовку"
                )
        except (Problem, ValueError) as e:
            self.info.setText(str(e))
            return
        if not ask(
            self,
            f"Отправить отклик на «{self.v.title}» в «{self.v.company}» с резюме «{resume.name}» и письмом из карточки? После подтверждения данные будут переданы HH.ru через API Anything.",
        ):
            return
        self.save()

        def refresh(control, emit):
            hh = HHClient(None, self.win.db, control, interval=self.win.s.interval, writes=True)
            try:
                fresh = hh.details(self.v)
                self.win.db.details(fresh)
                if fresh.applied:
                    self.win.db.sync_reply(fresh.id, UNKNOWN)
                elif not fresh.archived and fresh != self.v:
                    self.win.db.update(
                        self.key,
                        MANUAL,
                        "Вакансия изменилась. Повторите анализ",
                        queued=False,
                        assessment=None,
                        seconds=None,
                    )
                if fresh.archived or fresh.applied or fresh != self.v:
                    raise Problem(
                        "Вакансия изменилась, закрыта или отклик уже существует. Проверьте карточку"
                    )
                hh.application_status(fresh, resume, self.job["letter"])
                # Persist UNKNOWN before the write; crashes and timeouts cannot resend it.
                self.win.db.authorize_handoff(self.key, True)
                hh.submit(fresh, resume, self.job["letter"], confirmed=True)
                self.win.db.sync_reply(fresh.id, "Отклик на HH.ru")
            finally:
                hh.close()

        def ready(_):
            self.win.note("Отклик подтверждён в истории HH.ru")
            self.win.go(8)

        self.job["letter"] = self.letter.toPlainText()
        self.accept()
        self.win.work("Отправка отклика", refresh, ready, lambda _: self.win.go(8))
