import json
from typing import Literal, get_args, get_origin

from pydantic import ValidationError
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from ..models import Profile, Prompt, Resume, Rule, Template
from .widgets import ask, box, btn, combo, disclosure, label, row, scroll


def error_text(e):
    if isinstance(e, ValidationError):
        err = e.errors(include_input=False)[0]
        if err["type"] == "value_error":
            return err["msg"].removeprefix("Value error, ")
        return (
            "Проверьте поле «"
            + " / ".join(map(str, err["loc"]))
            + "». Значение отсутствует или выходит за допустимые пределы."
        )
    return "Проверьте формат полей и JSON."


class Form(W.QWidget):
    """Reusable typed editors. Only explicit fields are updated on save."""

    def __init__(self, model, win):
        super().__init__()
        self.win = win
        self.model = model
        self.layout_ = box(self, space=12)
        self.tabs = W.QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setTabBarAutoHide(True)
        self.layout_.addWidget(self.tabs)
        self.readers = {}
        self.widgets = {}
        self.pickers = {}
        self.error = label("", "accent", True)
        self.layout_.addWidget(self.error)
        self.error.hide()

    def tab(self, name, tip=""):
        body = W.QWidget()
        self.tabs.addTab(scroll(body), name)
        self.stack = box(body, margin=10, space=9)
        if tip:
            self.stack.addWidget(label(tip, "muted", True))
        self.stack.addLayout(self._fields())
        self.stack.addStretch()
        return self.form

    def section(self, name, tip=""):
        body = W.QWidget()
        content = box(body, margin=8)
        if tip:
            content.addWidget(label(tip, "muted", True))
        content.addLayout(self._fields())
        self.stack.insertWidget(self.stack.count() - 1, disclosure(name, body))
        self.stack.insertWidget(self.stack.count() - 1, body)
        return self.form

    def _fields(self):
        self.form = W.QFormLayout()
        self.form.setHorizontalSpacing(18)
        self.form.setVerticalSpacing(9)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        self.form.setRowWrapPolicy(W.QFormLayout.WrapLongRows)
        return self.form

    def add(self, key, title, options=None, *, multi=0, placeholder="", choose=False):
        val = getattr(self.model, key)
        if isinstance(val, bool):
            w = W.QCheckBox(title)
            w.setChecked(val)
            get = w.isChecked
            self.form.addRow(w)
        else:
            if (
                options is not None
                or get_origin(type(self.model).model_fields[key].annotation) is Literal
                and isinstance(val, str)
            ):
                values = (
                    options
                    if options is not None
                    else get_args(type(self.model).model_fields[key].annotation)
                )
                w = combo(values, val, editable=choose)
                get = w.currentText if choose else w.currentData
                if val and w.findData(val) < 0 and not choose:
                    w.addItem("Недоступно · выберите замену", val)
                    w.setCurrentIndex(w.count() - 1)
            elif isinstance(val, (float, int)):
                w = W.QDoubleSpinBox() if isinstance(val, float) else W.QSpinBox()
                meta = type(self.model).model_fields[key].metadata
                w.setRange(
                    next((m.ge for m in meta if hasattr(m, "ge")), 0),
                    next((m.le for m in meta if hasattr(m, "le")), 10**9),
                )
                w.setValue(val)
                if isinstance(val, float):
                    w.setSingleStep(0.1)
                get = w.value
            elif multi or isinstance(val, dict):
                w = W.QPlainTextEdit()
                w.setPlainText(
                    json.dumps(val, ensure_ascii=False) if isinstance(val, dict) else val
                )
                w.setMinimumHeight(multi or 70)
                w.setMaximumHeight(max(130, multi * 2))
                w.setPlaceholderText(placeholder)
                get = (
                    (lambda: json.loads(w.toPlainText() or "{}"))
                    if isinstance(val, dict)
                    else w.toPlainText
                )
            else:
                w = W.QLineEdit()
                if isinstance(val, list):
                    w.setText("; ".join(val))

                    def get():
                        return [x.strip() for x in w.text().split(";") if x.strip()]
                else:
                    w.setText(val)
                    get = w.text
                w.setPlaceholderText(placeholder)
            self.form.addRow(title, w)
        self.widgets[key] = w
        self.readers[key] = get
        return w

    def values(self):
        return {k: fn() for k, fn in self.readers.items()}

    def read(self):
        try:
            item = type(self.model).model_validate({**self.model.model_dump(), **self.values()})
            self.error.hide()
            return item
        except (ValueError, TypeError) as e:
            self.fail(error_text(e))
            return None

    def fail(self, message):
        self.error.setText(message)
        self.error.show()

    def picker(self, key, title, choices):
        w = self.add(key, title)
        if not choices:
            return

        def select():
            d = W.QDialog(self)
            d.setWindowTitle(title)
            d.resize(510, min(440, self.win.height() - 24))
            b = box(d, margin=14)
            search = W.QLineEdit()
            search.setPlaceholderText("Начните вводить название")
            b.addWidget(search)
            available = W.QListWidget()
            b.addWidget(available)
            data = choices if isinstance(choices, dict) else {x: x for x in choices}
            selected = set(self.readers[key]())

            def render():
                available.clear()
                for code, name in data.items():
                    if search.text().casefold() not in name.casefold():
                        continue
                    item = W.QListWidgetItem(name + (" · " + code if code != name else ""))
                    item.setData(Qt.UserRole, code)
                    item.setCheckState(Qt.Checked if code in selected else Qt.Unchecked)
                    available.addItem(item)
                    if available.count() >= 400:
                        break

            def change(item):
                (selected.add if item.checkState() == Qt.Checked else selected.discard)(
                    item.data(Qt.UserRole)
                )

            available.itemChanged.connect(change)
            search.textChanged.connect(render)
            render()
            b.addWidget(label("До 400 значений. Уточните запрос, чтобы сузить список.", "muted"))
            b.addLayout(row(None, btn("Применить", d.accept, "primary")))
            if d.exec():
                w.setText("; ".join(sorted(selected)))

        self.pickers[key] = btn("Справочник", select, "link")
        self.form.addRow(self.pickers[key])


class Rules(W.QWidget):
    def __init__(self, rules):
        super().__init__()
        b = box(self)
        self.rows = box()
        self.fields = []
        b.addLayout(self.rows)
        b.addLayout(row(btn("Добавить условие", lambda: self.add(None), "", "plus"), None))
        for r in rules:
            self.add(r)

    def add(self, rule):
        body = W.QWidget()
        parts = box(body, True)
        field = combo(get_args(Rule.model_fields["field"].annotation), rule.field if rule else None)
        op = combo(get_args(Rule.model_fields["op"].annotation), rule.op if rule else None)
        value = W.QLineEdit(rule.value if rule else "")
        value.setPlaceholderText("Значение")
        group = (field, op, value)
        self.fields.append(group)

        def remove():
            self.fields.remove(group)
            body.deleteLater()

        for w in (*group, btn("", remove, "danger", "close")):
            parts.addWidget(w)
        self.rows.addWidget(body)

    def read(self):
        return [
            dict(field=f.currentText(), op=o.currentText(), value=v.text())
            for f, o, v in self.fields
        ]


def profile_form(win, p):
    form = Form(p, win)
    tab, add = form.tab, form.add
    profile = tab("Профиль", "Запросы и условия поиска задаются на вкладке «Фильтры».")
    add("name", "Название")
    add("enabled", "Участвует в поиске")
    add("queries", "Запросы HH.ru", placeholder="Аналитик; Аналитик данных")
    form.section("Сортировка, страницы и давность вакансий")
    add("priority", "Приоритет (выше — раньше)")
    add("sort", "Порядок результатов")
    add("pages", "Страниц на запрос")
    add("per_page", "Вакансий на странице")
    add("days", "Возраст, дней (0 — любой)")
    form.form = profile
    for model, key, title in [
        (Resume, "resume", "Резюме"),
        (Prompt, "prompt", "Инструкция"),
        (Template, "template", "Письмо"),
    ]:
        add(key, title, [("По умолчанию", "")] + [(x.name, x.id) for x in win.db.items(model)])
    add("use_ai", "Оценивать вакансии с ИИ")
    add("threshold", "Балл ИИ от")
    main = tab(
        "Фильтры",
        "Разделяйте значения знаком «;». Пустое поле или ноль в зарплате снимает ограничение.",
    )
    limits = form.section("Оценка ИИ и лимит откликов")
    tab("Дополнительно")
    words = form.section("Слова и навыки", "Запреты действуют при любой логике. Разделитель — «;».")
    for key, text in [
        ("titles", "Должности (ИЛИ)"),
        ("mandatory", "Обязательные слова"),
        ("logic", "Логика обязательных слов"),
        ("forbidden", "Исключить слова"),
        ("match", "Совпадение"),
        ("case", "Учитывать регистр"),
        ("required_skills", "Все обязательные навыки"),
        ("unwanted_skills", "Запрещённые навыки"),
    ]:
        add(key, text)
    form.picker(
        "fields", "Поля для поиска", ["Название", "Описание", "Навыки", "Требования", "Обязанности"]
    )
    pay = form.section("Зарплата и налоги", "Суммы сравниваются без конвертации.")
    add(
        "pay_period",
        "Единица оплаты",
        [
            ("За месяц", "MONTH"),
            ("За час", "HOUR"),
            ("За смену", "SHIFT"),
            ("За услугу", "SERVICE"),
            ("За вахту", "FLY_IN_FLY_OUT"),
        ],
    )
    add("salary_min", "Зарплата от")
    add("salary_max", "Зарплата до")
    add("currency", "Валюта", ["RUR", "USD", "EUR", "KZT", "BYR", "UZS"], choose=True)
    add("salary_mode", "Проверка вилки")
    add("allow_missing", "Разрешить без зарплаты")
    add("tax", "Налоги")
    add("tolerance", "Допуск, %")
    conditions = form.section(
        "График, занятость и исключения",
        "Названия как на HH.ru, разделитель — «;». Справочники доступны в настройках.",
    )
    refs = win.db.get("dictionaries", {})
    for k, t in [
        ("areas", "Регионы (коды HH.ru)"),
        ("cities", "Города"),
        ("excluded_cities", "Исключённые города и коды"),
        ("formats", "Формат работы"),
        ("experiences", "Опыт"),
        ("employment", "Занятость"),
        ("schedules", "График"),
    ]:
        form.picker(k, t, refs.get(k, []))
    add("tests", "Исключить вакансии с тестом")
    add("seen", "Не брать просмотренные карточки")
    add("processed", "Исключать обработанные вакансии")
    companies = form.section(
        "Работодатели", "Точные названия или ID через «;». Чёрный список важнее."
    )
    add("white", "Только эти компании")
    add("black", "Исключить компании")
    add("agencies", "Пропустить агентства при наличии признака")
    add("employer_limit", "На работодателя (0 — без лимита)")
    add("employer_days", "Период лимита в днях")
    add("profile_limit", "Лимит профиля в сутки")
    form.section(
        "Свои правила и ограничения ИИ",
        "Нужны все условия. Балл ИИ проверяется после анализа.",
    )
    add(
        "exclusions",
        "Исключить по смыслу (ИИ)",
        placeholder="Холодные звонки; Командировки; Переезд",
    )
    form.form.addRow(label("Разделяйте ограничения знаком «;». Нужен анализ ИИ.", "muted", True))
    rules = Rules(p.rules)
    form.form.addRow(rules)
    form.readers["rules"] = rules.read
    form.rules = rules

    # Move the existing editors and their optional dictionary buttons together.
    grid = W.QGridLayout()
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(10)
    grid.setColumnMinimumWidth(2, 8)
    grid.setColumnStretch(1, 1)
    grid.setColumnStretch(4, 1)
    main.addRow(grid)
    for i, (source, key) in enumerate(
        [
            (profile, "queries"),
            (words, "titles"),
            (words, "mandatory"),
            (words, "forbidden"),
            (pay, "salary_min"),
            (pay, "currency"),
            (conditions, "cities"),
            (conditions, "areas"),
            (conditions, "formats"),
            (conditions, "experiences"),
        ]
    ):
        editor = form.widgets[key]
        field = source.takeRow(editor)
        column = (i % 2) * 3
        grid.addWidget(field.labelItem.widget(), i // 2, column)
        if key in form.pickers:
            button = form.pickers[key]
            source.takeRow(button)
            grid.addLayout(row(editor, button, space=4), i // 2, column + 1)
        else:
            grid.addWidget(editor, i // 2, column + 1)
    profile.takeRow(form.widgets["use_ai"])
    limits.addRow(form.widgets["use_ai"])
    for source, key in [(profile, "threshold"), (companies, "profile_limit")]:
        editor = form.widgets[key]
        field = source.takeRow(editor)
        editor.setMaximumWidth(240)
        limits.addRow(field.labelItem.widget(), editor)
    return form


class Profiles(W.QWidget):
    def __init__(self, win, filters=False):
        super().__init__()
        self.win = win
        self.filters = filters
        layout = box(self, space=12)
        if not filters:
            layout.addLayout(
                row(
                    btn("Создать", lambda: self.new(False), "", "plus"),
                    btn("Дублировать", lambda: self.new(True), "", "copy"),
                    btn("Удалить", self.remove, "danger"),
                    None,
                    btn("Импорт", self.load),
                    btn("Экспорт", self.export),
                )
            )
        self.current = win.profile()
        if self.current:
            self.form = profile_form(win, self.current)
            if filters:
                self.form.tabs.setCurrentIndex(1)
            layout.addWidget(self.form)
            layout.addLayout(
                row(
                    btn("Сохранить профиль", self.save, "primary", "check"),
                    btn("Запустить выбранные", self.run_group),
                    None,
                )
            )
        else:
            layout.addWidget(btn("Создать профиль поиска", lambda: self.new(False)))
            layout.addStretch()

    def save(self):
        if self.win.idle() and (item := self.form.read()):
            self.win.db.save(item)
            self.current = item
            self.win.reload_profiles()
            self.win.note("Профиль сохранён")
            return True
        return False

    def run_group(self):
        if not self.save():
            return
        d = W.QDialog(self)
        d.setWindowTitle("Запуск нескольких профилей")
        b = box(d, margin=16)
        checks = []
        listing = W.QListWidget()
        for p in self.win.db.items(Profile):
            if p.enabled:
                item = W.QListWidgetItem(p.name)
                item.setCheckState(Qt.Checked)
                listing.addItem(item)
                checks.append((p, item))
        b.addWidget(listing)
        b.addWidget(btn("Запустить", d.accept, "primary"))
        if d.exec():
            self.win.start([p for p, item in checks if item.checkState() == Qt.Checked])

    def insert(self, p):
        self.win.db.save(p)
        self.win.save_settings(active=p.id)
        self.win.reload_profiles()
        self.win.go(2)

    def new(self, copy):
        if not self.win.idle():
            return
        p = Profile(name="Новый поиск")
        if copy and self.current:
            p = self.current.model_copy(
                update={"id": p.id, "name": self.current.name[:285] + " · Копия", "enabled": False}
            )
        self.insert(p)

    def remove(self):
        if (
            self.current
            and self.win.idle()
            and ask(self, "Удалить профиль? Найденные вакансии сохранятся.")
        ):
            self.win.db.remove(self.current)
            self.win.reload_profiles()
            self.win.go(2)

    def export(self):
        if not self.save() or not ask(
            self,
            "Сохранить правила и поисковые слова без названия, резюме, шаблона и ссылок на инструкции? Проверьте текст фильтров на личные данные.",
        ):
            return
        file = W.QFileDialog.getSaveFileName(
            self, "Экспорт", str(self.win.root / "exports" / "profile.json"), "JSON (*.json)"
        )[0]
        if file:
            try:
                from pathlib import Path

                Path(file).write_text(self.current.portable(), encoding="utf-8")
            except OSError:
                self.win.note("Не удалось записать профиль", True)

    def load(self):
        if not self.win.idle():
            return
        file = W.QFileDialog.getOpenFileName(self, "Импорт", "", "JSON (*.json)")[0]
        if file:
            try:
                from pathlib import Path

                with Path(file).open("rb") as f:
                    self.insert(Profile.load_profile(f.read(250001)))
            except (OSError, ValueError):
                self.win.note("Не удалось прочитать профиль. Проверьте JSON", True)
