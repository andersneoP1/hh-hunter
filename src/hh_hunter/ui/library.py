import time
from pathlib import Path

from PySide6 import QtWidgets as W

from ..api.hh_client import HHClient
from ..api.ollama_client import OllamaClient, safe_url
from ..api.transport import Problem
from ..models import DEFAULT_PROMPT, Profile, Prompt, Resume, Template
from ..services.documents import import_text, prepare_letter
from .catalog import explanation, read_only
from .forms import Form
from .widgets import ask, box, btn, combo, label, row


def run_hh(win, title, method, done, fail=None):
    def task(control, emit):
        client = HHClient(None, win.db, control, interval=win.s.interval)
        try:
            return getattr(client, method)()
        finally:
            client.close()

    def ready(data):
        win.hh_status = "Подключено"
        done(data)

    def failed(error):
        win.hh_status = "Нет доступа"
        if fail:
            fail(error)

    win.work(title, task, ready, failed)


def run_ai(win, s, title, fn, done, fail=None):
    def task(control, emit):
        client = OllamaClient(s, control)
        try:
            return fn(client)
        finally:
            client.close()

    def ready(result):
        win.ai_status = "Подключено"
        done(result)

    def failed(error):
        win.ai_status = "Ошибка"
        if fail:
            fail(error)

    return win.work(title, task, ready, failed)


def select_file(parent):
    return W.QFileDialog.getOpenFileName(
        parent, "Импорт резюме", "", "Документы (*.txt *.docx *.pdf)"
    )[0]


def sync_resumes(win, ready, fail=None):
    def done(resumes):
        local = {r.remote_id: r for r in win.db.items(Resume) if r.remote_id}
        for r in resumes:
            if old := local.pop(r.remote_id, None):
                r.context = old.context
                r.candidate = old.candidate
            win.db.save(r)
        for old in local.values():
            old.status = "Недоступно на HH.ru"
            win.db.save(old)
        ready(resumes)

    run_hh(win, "Загрузка резюме", "resumes", done, fail)


class Library(W.QWidget):
    def __init__(self, win, model):
        super().__init__()
        self.win = win
        self.model = model
        self.output = []
        layout = box(self)
        self.pick = combo()
        self.pick.setMinimumWidth(270)
        layout.addLayout(
            row(
                self.pick,
                btn("Создать", self.new, "", "plus"),
                btn("Удалить", self.remove, "danger"),
                None,
            )
        )
        self.holder = box()
        layout.addLayout(self.holder, 1)
        actions = row(btn("Сохранить", self.save, "primary", "check"))
        if model == Resume:
            actions.addWidget(btn("Из файла", self.load))
            actions.addWidget(btn("Обновить с HH.ru", self.sync))
            actions.addWidget(btn("По умолчанию", self.default))
        else:
            actions.addWidget(btn("Проверить на вакансии", self.preview))
            if model == Prompt:
                actions.addWidget(btn("Вернуть инструкцию", self.reset))
        actions.addStretch()
        layout.addLayout(actions)
        self.pick.currentIndexChanged.connect(self.render)
        self.refill()

    def refill(self, current=""):
        self.pick.blockSignals(True)
        self.pick.clear()
        for item in self.win.db.items(self.model):
            self.pick.addItem(
                item.name + ("  ·  по умолчанию" if item.id == self.win.s.default_resume else ""),
                item.id,
            )
        self.pick.setCurrentIndex(max(0, self.pick.findData(current)))
        self.pick.blockSignals(False)
        self.render()

    def render(self):
        item = self.win.db.find(self.model, self.pick.currentData()) or self.model(
            name="Новая запись"
        )
        if self.holder.count():
            self.holder.takeAt(0).widget().deleteLater()
        f = self.form = Form(item, self.win)
        self.holder.addWidget(f)
        if self.model == Resume:
            tip = "Изменения локальные. Обновление с HH.ru заменит импортированные поля."
            f.tab("Резюме", tip)
            f.form.addRow("Статус", label(item.status, "accent"))
            f.add("name", "Название")
            f.add("text", "Текст резюме", multi=145)
            f.add("context", "Контекст для ИИ", multi=65)
            f.tab(
                "Для письма",
                "Только проверенные факты для шаблонов и анализа.",
            )
            f.add("candidate", "Имя")
            f.add("role", "Желаемая должность")
            f.add("skills", "Навыки")
            f.add("experience", "Опыт", multi=145)
        elif self.model == Template:
            f.tab(
                "Шаблон",
                "Переменные — {vacancy}, {company}, {name}, {skills}, {experience}, {role}. Настройки ИИ — в «Генерации».",
            )
            f.add("name", "Название")
            f.add("mode", "Режим")
            f.add("text", "Текст", multi=158)
            f.add("variables", "Свои переменные (JSON)")
            f.form.addRow("", label('Пример  {"city":"Казань"}  →  {city}', "muted"))
            f.tab(
                "Генерация",
                "Разделяйте фразы знаком «;». Проверка действует и для готовых шаблонов.",
            )
            for k, t in [
                ("length", "Желаемый объём, знаков"),
                ("style", "Стиль"),
                ("formality", "Формальность"),
                ("language", "Язык"),
                ("required", "Обязательные фразы"),
                ("forbidden", "Запрещённые фразы"),
            ]:
                f.add(k, t)
            f.add("instructions", "Рекомендации", multi=90)
        else:
            f.tab(
                "Инструкция",
                "Оценка ИИ приблизительна. Фильтры важнее. Выберите инструкцию в профиле.",
            )
            f.add("name", "Название")
            f.add("text", "Инструкция", multi=240)

    def save(self):
        if self.win.idle() and (item := self.form.read()):
            self.win.db.save(item)
            self.refill(item.id)
            self.win.note("Сохранено")
            return item
        return None

    def new(self):
        if self.win.idle():
            item = self.model(
                name={Resume: "Новое резюме", Prompt: "Новая инструкция", Template: "Новое письмо"}[
                    self.model
                ]
            )
            self.win.db.save(item)
            self.refill(item.id)

    def remove(self):
        if not self.win.idle() or not self.pick.count():
            return
        if self.pick.count() == 1 and self.model != Resume:
            self.win.note("Создайте замену перед удалением последнего набора", True)
            return
        if ask(self, "Удалить запись? В профилях с этой записью потребуется выбрать замену."):
            self.win.db.remove(self.form.model)
            if self.win.s.default_resume == self.form.model.id:
                self.win.save_settings(default_resume="")
            self.refill()

    def default(self):
        if item := self.save():
            self.win.save_settings(default_resume=item.id)
            self.refill(item.id)

    def load(self):
        if self.win.idle() and (file := select_file(self)):

            def done(text):
                item = Resume(name=Path(file).stem, text=text)
                self.win.db.save(item)
                self.refill(item.id)
                self.win.note("Создано новое локальное резюме. Проверьте текст")

            self.win.work("Импорт документа", lambda c, e: import_text(Path(file)), done)

    def sync(self):
        if ask(
            self,
            "Обновить локальные копии с HH.ru? Сохранятся дополнительный контекст и имя для письма.",
        ):

            def done(data):
                self.refill(data[0].id if data else "")
                self.win.note(f"Получено резюме · {len(data)}")

            sync_resumes(self.win, done)

    def reset(self):
        self.form.widgets["text"].setPlainText(DEFAULT_PROMPT)

    def preview(self):
        jobs = self.win.db.jobs(self.win.s.source)
        item = self.form.read()
        if not jobs:
            self.win.note("Сначала выполните поиск вакансий", True)
            return
        if not item:
            return
        values = [j["v"].title + " · " + j["v"].company + " · " + j["profile_name"] for j in jobs]
        title, ok = W.QInputDialog.getItem(self, "Пробная проверка", "Вакансия", values, 0, False)
        if not ok:
            return
        j = jobs[values.index(title)]
        v = j["v"]
        r = self.win.db.find(Resume, j["resume"])
        p = self.win.db.find(Profile, j["profile"])
        if not p:
            self.win.note("Исходный профиль удалён", True)
            return

        def generate(ai):
            if self.model == Prompt:
                return explanation(ai.assess(v, p, r, item)[0])
            return prepare_letter(item, v, r, ai) or "Выбран режим без письма"

        def ready(text):
            self.output.append((item.name + " · " + v.title, text))
            self.output = self.output[-5:]
            d = W.QDialog(self)
            d.setWindowTitle("Предпросмотр · сравнение последних проверок")
            d.resize(740, min(490, self.win.height() - 24))
            layout = box(d, margin=16)
            tabs = W.QTabWidget()
            for name, out in self.output:
                tabs.addTab(read_only(out), name)
            tabs.setCurrentIndex(tabs.count() - 1)
            layout.addWidget(tabs)
            layout.addWidget(btn("Закрыть", d.close))
            d.exec()

        run_ai(self.win, self.win.s, "Пробная проверка", generate, ready)


class ModelPage(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = box(self)
        self.tabs = W.QTabWidget()
        layout.addWidget(self.tabs)
        model = W.QWidget()
        b = box(model, margin=6, space=7)
        f = self.form = Form(win.s, win)
        b.addWidget(f)
        connection = f.tab(
            "Подключение",
            "Выберите модель на этом компьютере. Облачные модели отключены.",
        )
        address = f.add("url", "Адрес Ollama")
        self.models = f.add("model", "Модель", [win.s.model], choose=True)
        model_row = connection.takeRow(self.models)
        self.models.setMinimumWidth(310)
        connection.addRow(
            model_row.labelItem.widget(), row(self.models, btn("Обновить список", self.tags), None)
        )
        timeout = f.add("timeout", "Таймаут, с")
        advanced = f.section(
            "Подключение и параметры модели",
            "Для 8 ГБ видеопамяти начните с одной вакансии и контекста 4096. При ошибках выключите рассуждения.",
        )
        f.add("fallback", "Ручная проверка без Ollama")
        f.add("cache", "Повторно использовать результаты оценки")
        for editor in (address, timeout):
            field = connection.takeRow(editor)
            editor.setMaximumWidth(400)
            advanced.addRow(field.labelItem.widget(), editor)
        for k, t in [
            ("temperature", "Температура"),
            ("context", "Окно контекста"),
            ("output", "Лимит токенов ответа"),
            ("description", "Символов описания"),
            ("reasoning", "Рассуждения"),
            ("keep_alive", "Удержание в памяти"),
            ("parallel", "Параллельных задач"),
        ]:
            f.add(k, t).setMaximumWidth(400)
        self.result = label("", "muted", True)
        b.addWidget(self.result)
        b.addLayout(
            row(btn("Сохранить", self.save, "primary"), btn("Проверить ответ", self.probe), None)
        )
        self.tabs.addTab(model, "Ollama")
        self.tabs.addTab(Library(win, Prompt), "Инструкции для ИИ")

    def get_settings(self):
        s = self.form.read()
        if s:
            try:
                safe_url(s.url)
                return s
            except Problem as e:
                self.form.fail(str(e))

    def save(self):
        if self.win.idle() and self.get_settings():
            self.win.save_settings(**self.form.values())
            self.result.setText("Параметры сохранены")

    def tags(self):
        if s := self.get_settings():

            def done(models):
                self.models.clear()
                self.models.addItems(models)
                if s.model in models:
                    self.models.setCurrentText(s.model)
                self.result.setText(f"Установлено моделей · {len(models)}")

            run_ai(self.win, s, "Проверка Ollama", lambda ai: ai.tags(), done, self.result.setText)

    def probe(self):
        if s := self.get_settings():
            start = time.monotonic()
            run_ai(
                self.win,
                s,
                "Ответ модели",
                lambda ai: ai.probe(),
                lambda text: self.result.setText(f"{text}  ·  {time.monotonic() - start:.1f} с"),
                self.result.setText,
            )
