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
        self.setWindowTitle("HH Hunter · Настройка")
        self.resize(610, min(410, win.height() - 15))
        layout = box(self, margin=20, space=12)
        self.step = label("", "accent")
        layout.addLayout(row(glyph("logo", "", 27), label("HH Hunter", "brand"), None, self.step))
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
        self.skip = btn("Настроить позже", self.reject, "link")
        layout.addLayout(row(self.skip, None, self.back, self.forward))
        self.models = combo([win.s.model], win.s.model, True)
        self.models.setMinimumWidth(270)
        self.resumes = combo()
        self.update_resumes()
        p = win.profile()
        self.name = W.QLineEdit(p.name if p else "Первый поиск")
        self.query = W.QLineEdit("; ".join(p.queries) if p else "")
        self.query.setPlaceholderText("Запросы через «;» (необязательно)")
        self.source = combo([DEMO, LIVE, LOCAL], win.s.source)
        self.mode = combo([TEST, SEMI], TEST)
        self.text = W.QPlainTextEdit()
        self.text.setPlaceholderText("Вставленный текст сохранится как новое локальное резюме.")
        self.text.setMaximumHeight(105)
        self.add(
            "Настройка поиска",
            "Начните с демо. Нажмите «Далее», чтобы пропустить шаг. К мастеру можно вернуться в настройках.",
            label(
                "Анализ резюме и писем выполняется локально.\nПри подтверждённом отклике письмо и выбранное резюме передаются HH.ru через API Anything.",
                "accent",
                True,
            ),
        )
        self.add(
            "Проверка Ollama",
            "Запустите Ollama. Модели не скачиваются автоматически.",
            label(win.s.url, "accent"),
            btn("Найти локальные модели", self.tags),
        )
        self.add(
            "Локальная модель",
            "Выберите модель. Без Ollama вакансии останутся для ручной проверки.",
            self.models,
            btn("Обновить список", self.tags),
        )
        self.add(
            "Проверка ответа",
            "В запросе нет личных данных. При первом запуске модель может загружаться дольше.",
            btn("Проверить модель", self.probe),
        )
        self.add(
            "Подключение HH.ru",
            "Для поиска через API Anything нужен Node.js 22.13+. Публичные вакансии доступны без входа.",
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
            "Введите название профиля и запросы. Остальные условия — в разделе «Фильтры».",
            self.name,
            self.query,
        )
        self.add(
            "Источник и режим",
            "Начните с демо в тестовом режиме. В полуавтоматическом режиме API Anything отправит отклик после вашего подтверждения в карточке.",
            self.source,
            self.mode,
        )
        self.add(
            "Параметры выбраны",
            "Сохраните параметры и нажмите «Запустить поиск». Результаты — в разделе «Вакансии», письма — в «Очереди».",
            label(
                "Оценка ИИ приблизительна. Всегда проверяйте письмо и условия вакансии.",
                "muted",
                True,
            ),
        )
        self.change(0)

    def add(self, title, tip, *widgets):
        page = W.QWidget()
        body = box(page, space=10)
        body.addWidget(label(title, "title", True))
        body.addWidget(label(tip, "muted", True))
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
            and self.source.currentData() != LIVE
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
