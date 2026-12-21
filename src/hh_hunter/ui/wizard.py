from pathlib import Path

from PySide6 import QtWidgets as W

from ..models import DEMO, LIVE, LOCAL, SEMI, TEST, Profile, Resume
from ..services.documents import import_text
from .library import run_ai, select_file, sync_resumes
from .login import Login
from .widgets import box, btn, combo, glyph, label, row


class Wizard(W.QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("HH Hunter · Первоначальная настройка")
        self.resize(690, 500)
        layout = box(self, margin=28, space=18)
        self.step = label("", "accent")
        layout.addLayout(row(glyph("logo", "", 35), label("HH Hunter", "brand"), None, self.step))
        self.bar = W.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximum(9)
        layout.addWidget(self.bar)
        self.pages = W.QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.message = label("", "accent", True)
        layout.addWidget(self.message)
        self.back = btn("Назад", lambda: self.change(-1))
        self.forward = btn("Далее", lambda: self.change(1), "primary")
        self.skip = btn("Завершить позже", self.reject, "link")
        layout.addLayout(row(self.skip, None, self.back, self.forward))
        self.models = combo([win.s.model], win.s.model, True)
        self.models.setMinimumWidth(270)
        self.resumes = combo()
        self.update_resumes()
        p = win.profile()
        self.name = W.QLineEdit(p.name if p else "Первый поиск")
        self.query = W.QLineEdit("; ".join(p.queries) if p else "")
        self.query.setPlaceholderText("Запросы через «;» или оставьте поле пустым")
        self.source = combo([DEMO, LIVE, LOCAL], win.s.source)
        self.mode = combo([TEST, SEMI], TEST)
        self.text = W.QPlainTextEdit()
        self.text.setPlaceholderText("Или вставьте текст. Он сохранится в новом локальном резюме.")
        self.text.setMaximumHeight(105)
        self.add(
            "Умный поиск работы с локальным ИИ",
            "Настройте поиск и соберите очередь откликов. Для знакомства достаточно демо-данных. Любой шаг можно пропустить кнопкой «Далее». Мастер доступен в настройках.",
            label(
                "Ваши резюме и письма остаются на этом компьютере.\nРеальная отправка выполняется вами на сайте HH.ru.",
                "accent",
                True,
            ),
        )
        self.add(
            "Проверка Ollama",
            "Запустите Ollama на этом компьютере. Модели автоматически не скачиваются.",
            label(win.s.url, "accent"),
            btn("Найти локальные модели", self.tags),
        )
        self.add(
            "Локальная модель",
            "Выберите одну из найденных моделей. Если Ollama нет, поиск оставит вакансии для ручной проверки.",
            self.models,
            btn("Обновить список", self.tags),
        )
        self.add(
            "Проверка ответа",
            "Пробный запрос не содержит персональных данных. Первая загрузка модели в память может занять время.",
            btn("Проверить модель", self.probe),
        )
        self.add(
            "Подключение HH.ru",
            "Для поиска по реальным вакансиям потребуется зарегистрированное приложение и вход соискателя через системный браузер. Для демо этот шаг не нужен.",
            btn("Подключить HH.ru", self.login),
        )
        self.add(
            "Ваше резюме",
            "Выберите резюме по умолчанию или добавьте текст. Проверьте импорт перед анализом.",
            self.resumes,
            self.text,
            row(btn("Импорт файла", self.load), btn("Загрузить с HH.ru", self.sync)),
        )
        self.add(
            "Профиль поиска",
            "Задайте название и поисковые слова для активного профиля. Условия и порог оценки можно уточнить в разделе «Умные фильтры».",
            self.name,
            self.query,
        )
        self.add(
            "Источник и режим",
            "Для первого запуска рекомендуем демо и тестовый режим. В полуавтоматическом режиме приложение подготовит письмо, а вы отправите его на сайте.",
            self.source,
            self.mode,
        )
        self.add(
            "Всё готово для поиска",
            "Сохраните параметры и нажмите «Запустить». Результаты появятся в разделе «Поиск вакансий». Для проверки писем откройте «Очередь откликов».",
            label(
                "Оценка ИИ приблизительна. Всегда проверяйте письмо и условия вакансии.",
                "muted",
                True,
            ),
        )
        self.change(0)

    def add(self, title, tip, *widgets):
        page = W.QWidget()
        body = box(page, space=14)
        body.addWidget(label(title, "title", True))
        body.addWidget(label(tip, "", True))
        for w in widgets:
            if isinstance(w, W.QLayout):
                body.addLayout(w)
            else:
                body.addWidget(w)
        body.addStretch()
        self.pages.addWidget(page)

    def change(self, delta):
        if self.win.worker:
            self.message.setText("Дождитесь окончания операции")
            return
        i = self.pages.currentIndex() + delta
        self.message.clear()
        if (
            i == 8
            and self.mode.currentData() == SEMI
            and (self.source.currentData() != LIVE or not self.win.vault.path.exists())
        ):
            self.message.setText("Полуавтоматический режим доступен только с подключённым HH.ru")
            return
        if i == 9:
            self.save()
            return
        self.pages.setCurrentIndex(i)
        self.bar.setValue(i + 1)
        self.step.setText(f"{i + 1}   /   9")
        self.back.setEnabled(i > 0)
        self.forward.setText("Сохранить" if i == 8 else "Далее")

    def tags(self):
        def done(models):
            self.models.clear()
            self.models.addItems(models)
            if self.win.s.model in models:
                self.models.setCurrentText(self.win.s.model)
            self.message.setText(f"Локальных моделей · {len(models)}")

        self.message.setText("Проверяем подключение…")
        run_ai(
            self.win,
            self.win.s,
            "Проверка Ollama",
            lambda ai: ai.tags(),
            done,
            self.message.setText,
        )

    def probe(self):
        self.message.setText("Ожидание ответа…")
        s = self.win.s.model_copy(update={"model": self.models.currentText() or self.win.s.model})
        run_ai(
            self.win,
            s,
            "Проверка модели",
            lambda ai: ai.probe(),
            self.message.setText,
            self.message.setText,
        )

    def login(self):
        if not self.win.worker and Login(self.win).exec():
            self.message.setText("Учётная запись подключена")

    def update_resumes(self):
        self.resumes.clear()
        self.resumes.addItem("Без резюме", "")
        for r in self.win.db.items(Resume):
            self.resumes.addItem(r.name, r.id)
        self.resumes.setCurrentIndex(max(0, self.resumes.findData(self.win.s.default_resume)))

    def sync(self):
        def done(records):
            self.update_resumes()
            self.message.setText(f"Загружено · {len(records)}")

        sync_resumes(self.win, done, self.message.setText)

    def load(self):
        if file := select_file(self):
            self.win.work(
                "Импорт резюме",
                lambda c, e: import_text(Path(file)),
                self.text.setPlainText,
                self.message.setText,
            )

    def save(self):
        p = self.win.profile() or Profile(name="Первый поиск")
        try:
            p = Profile.model_validate(
                {
                    **p.model_dump(),
                    "name": self.name.text().strip() or p.name,
                    "queries": [s.strip() for s in self.query.text().split(";") if s.strip()],
                }
            )
            rid = self.resumes.currentData()
            if text := self.text.toPlainText().strip():
                r = Resume(name="Локальное резюме", text=text)
                self.win.db.save(r)
                rid = r.id
            self.win.db.save(p)
            self.win.save_settings(
                default_resume=rid,
                active=p.id,
                mode=self.mode.currentData(),
                source=self.source.currentData(),
                model=self.models.currentText().strip() or self.win.s.model,
                onboarded=True,
            )
        except ValueError:
            self.message.setText(
                "Проверьте длину полей. Допускается до 300 знаков в запросе и 200 000 в резюме."
            )
            return
        self.win.reload_profiles()
        self.accept()

    def reject(self):
        if not self.win.worker:
            self.win.save_settings(onboarded=True)
            super().reject()
