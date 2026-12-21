from datetime import datetime, timedelta
from pathlib import Path

from PySide6 import QtWidgets as W

from ..models import Profile
from ..services.statistics import export, summarize
from .widgets import box, btn, card, combo, fill, label, row, table


def date(ts):
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y  %H:%M:%S")


class Events(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = box(self)
        self.level = combo([("Все уровни", ""), "INFO", "SUCCESS", "WARNING", "ERROR", "DEBUG"])
        self.query = W.QLineEdit()
        self.query.setPlaceholderText("Поиск по событиям")
        layout.addLayout(row(self.level, self.query, btn("Обновить", self.refresh)))
        tabs = W.QTabWidget()
        self.events = table(["Время", "Уровень", "Событие"])
        self.runs = table(["Начало", "Завершение", "Итоги"])
        tabs.addTab(self.events, "События")
        tabs.addTab(self.runs, "Запуски · " + win.s.source)
        for t in (self.events, self.runs):
            t.setColumnWidth(0, 177)
            t.setColumnWidth(1, 182 if t == self.runs else 112)
            t.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(tabs)
        layout.addLayout(
            row(
                btn("Копировать", lambda: self.copy(tabs.currentWidget()), "", "copy"),
                btn("Экспорт событий", self.save, "", "download"),
                None,
                btn("Папка логов", lambda: win.open(win.root / "logs")),
            )
        )
        self.query.textChanged.connect(self.refresh)
        self.level.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def copy(self, table):
        lines = [
            "  ".join(table.item(i.row(), c).text() for c in range(3))
            for i in table.selectionModel().selectedRows()
        ]
        if lines:
            W.QApplication.clipboard().setText("\n".join(lines))
        else:
            self.win.note("Выберите строки для копирования")

    def refresh(self):
        items = self.win.db.events()
        self.rows = [
            (e["id"], [date(e["created"]), e["level"], e["message"]])
            for e in items
            if self.level.currentData() in ("", e["level"])
            and self.query.text().casefold() in e["message"].casefold()
        ]
        fill(self.events, self.rows)
        fill(
            self.runs,
            [
                (
                    e["id"],
                    [
                        date(e["start"]),
                        date(e["finish"]) if e["finish"] else "Идёт",
                        e["summary"] or "",
                    ],
                )
                for e in self.win.db.sessions(self.win.s.source)
            ],
        )

    def save(self):
        path = W.QFileDialog.getSaveFileName(
            self, "Журнал", str(self.win.root / "exports" / "events.log"), "Журнал (*.log)"
        )[0]
        if path:
            try:
                Path(path).write_text(
                    "\n".join("  ".join(values) for _, values in self.rows), encoding="utf-8"
                )
                self.win.note("Журнал сохранён")
            except OSError:
                self.win.note("Файл недоступен", True)


class Statistics(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        layout = box(self, space=14)
        self.period = combo(
            [("Сегодня", 1), ("За 7 дней", 7), ("За 30 дней", 30), ("За всё время", 0)], 30
        )
        self.profile = combo(
            [("Все профили", "")] + [(p.name, p.id) for p in win.db.items(Profile)]
        )
        self.format = combo(["XLSX", "CSV", "JSON"])
        layout.addLayout(
            row(
                label(win.s.source, "badge"),
                self.period,
                self.profile,
                None,
                self.format,
                btn("Экспорт", self.save, "primary", "download"),
            )
        )
        self.holder = box()
        layout.addLayout(self.holder, 1)
        self.period.currentIndexChanged.connect(self.refresh)
        self.profile.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        if self.holder.count():
            self.holder.takeAt(0).widget().deleteLater()
        body = W.QWidget()
        self.holder.addWidget(body)
        layout = box(body, space=14)
        days = self.period.currentData()
        since = (
            (
                datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                - timedelta(days=days - 1)
            ).timestamp()
            if days
            else 0
        )
        self.jobs = self.win.db.jobs(self.win.s.source, since, self.profile.currentData())
        stats = summarize(self.jobs)
        summary, metrics = card()
        grid = W.QGridLayout()
        grid.setSpacing(14)
        metrics.addLayout(grid)
        for i, (name, value) in enumerate(
            (k, v) for k, v in stats.items() if not isinstance(v, dict)
        ):
            group = box(space=2)
            group.addWidget(label(name, "muted"))
            group.addWidget(label(value, "brand"))
            grid.addLayout(group, i // 4, i % 4)
        layout.addWidget(summary)
        layout.addWidget(
            label(
                "Период считается с даты первого обнаружения. Отправки учитываются по отметкам и истории. Зарплата группируется по нижней границе, если её нет — по верхней.",
                "muted",
                True,
            )
        )
        for k, values in stats.items():
            if not isinstance(values, dict):
                continue
            panel, b = card()
            b.addWidget(label(k, "head"))
            maximum = 100 if "%" in k else max(values.values(), default=1)
            if not values:
                b.addWidget(label("Нет данных за выбранный период", "muted"))
            for name, count in sorted(values.items(), key=lambda x: -x[1])[:10]:
                title = label(name, "", True)
                title.setFixedWidth(244)
                bar = W.QProgressBar()
                bar.setTextVisible(False)
                bar.setValue(int(100 * count / maximum))
                b.addLayout(row(title, bar, label(count, "accent")))
            layout.addWidget(panel)
        layout.addStretch()

    def save(self):
        suffix = self.format.currentText().lower()
        path = W.QFileDialog.getSaveFileName(
            self,
            "Экспорт",
            str(self.win.root / "exports" / ("report." + suffix)),
            suffix.upper() + " (*." + suffix + ")",
        )[0]
        if path:
            self.win.work(
                "Экспорт отчёта",
                lambda c, e: export(Path(path), self.jobs),
                lambda _: self.win.note("Отчёт сохранён"),
            )
