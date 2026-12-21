from datetime import datetime

from PySide6 import QtWidgets as W
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen

from ..models import DEMO, ERROR, PREPARED, REJECT, SENT, SKIP
from .widgets import box, btn, card, glyph, label, line, row, short


class Radar(W.QFrame):
    def __init__(self, c):
        super().__init__()
        self.c = c
        self.setMinimumHeight(174)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QLinearGradient(0, 0, r.width(), 50)
        shape.setColorAt(0, QColor(self.c["panel"]))
        shape.setColorAt(1, QColor(self.c["soft"]))
        p.setBrush(shape)
        p.setPen(QColor(self.c["line"]))
        p.drawRoundedRect(r, 15, 15)
        x, y = r.width() - 134, r.height() / 2
        if x < 570:
            return
        p.setClipRect(r.adjusted(0, 2, -2, -2))
        p.translate(x, y)
        color = QColor(self.c["accent"])
        p.setBrush(Qt.NoBrush)
        for radius, alpha in ((35, 83), (70, 55), (105, 39), (140, 25), (175, 15)):
            color.setAlpha(alpha)
            p.setPen(color)
            p.drawEllipse(QPointF(0, 0), radius, radius)
        p.setPen(QPen(color, 1, Qt.DashLine))
        p.drawLine(-176, 0, 180, 0)
        p.drawLine(0, -130, 0, 130)
        p.setPen(Qt.NoPen)
        for a in range(60):
            color.setAlpha(a + 1)
            p.setBrush(color)
            p.drawPie(-104, -104, 208, 208, (a - 28) * 16, 18)
        color.setAlpha(144)
        p.setPen(QPen(color, 1.3))
        p.drawLine(0, 0, 88, -55)
        for a, b in ((0, 0), (-45, -31), (34, 48), (72, -44), (-110, 33)):
            p.setPen(Qt.NoPen)
            color.setAlpha(34)
            p.setBrush(color)
            p.drawEllipse(QPointF(a, b), 9, 9)
            color.setAlpha(220)
            p.setBrush(color)
            p.drawEllipse(QPointF(a, b), 3.7, 3.7)


class Home(W.QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        c = win.c
        layout = box(self, space=16)
        banner = Radar(c)
        b = box(banner, margin=22, space=6)
        self.mode = label("", "accent")
        self.state = label("Готов к поиску", "brand")
        self.status = label("", "muted")
        self.status.setMinimumHeight(23)
        b.addWidget(self.mode)
        b.addWidget(self.state)
        b.addWidget(self.status)
        b.addStretch()
        self.bar = W.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximumWidth(440)
        self.progress = label("0 / 0", "muted")
        b.addLayout(row(self.bar, self.progress, None))
        layout.addWidget(banner)
        self.values = []
        metrics = row(space=12)
        for name, sym, shade in [
            ("Найдено", "search", "blue"),
            ("Оценено ИИ", "ai", "blue"),
            ("Подходят", "check", "accent"),
            ("В очереди", "queue", "accent"),
        ]:
            w, m = card(16, 6)
            m.addLayout(row(label(name, "muted"), None, glyph(sym, c[shade], 18)))
            number = label(0, "metric")
            self.values.append(number)
            m.addWidget(number)
            metrics.addWidget(w, 1)
        layout.addLayout(metrics)
        self.extra = label("", "muted")
        layout.addWidget(self.extra)
        bottom = row(space=14)
        w, m = card(18, 9)
        m.addLayout(
            row(
                label("Последние действия", "head"),
                None,
                btn("Журнал", lambda: win.go(10), "link", "arrow"),
            )
        )
        m.addWidget(line())
        self.feed = box(space=12)
        m.addLayout(self.feed)
        m.addStretch()
        bottom.addWidget(w, 5)
        w, m = card(18, 9)
        m.addLayout(
            row(label("Условия поиска", "head"), None, btn("Изменить", lambda: win.go(3), "link"))
        )
        m.addWidget(line())
        p = win.profile()
        if p:
            for title, val in [
                ("Запрос", ", ".join(p.queries) or "Любой"),
                ("Зарплата", f"от {p.salary_min:,} {p.currency}" if p.salary_min else p.currency),
                ("Формат", ", ".join(p.formats) or "Любой"),
                ("Порог ИИ", f"{p.threshold} из 100" if p.use_ai else "Вручную"),
                ("Правила", str(len(p.rules) + len(p.exclusions))),
            ]:
                value = label()
                short(value, val, 146)
                m.addLayout(row(label(title, "muted"), None, value))
        else:
            m.addWidget(label("Создайте первый профиль", "muted"))
        m.addStretch()
        bottom.addWidget(w, 4)
        layout.addLayout(bottom, 1)
        self.refresh()

    def refresh(self):
        win = self.win
        s = win.s
        self.mode.setText(
            ("ДЕМО-ДАННЫЕ" if s.source == DEMO else s.source.upper())
            + "    /    "
            + s.mode.upper()
            + " РЕЖИМ"
        )
        jobs = win.db.jobs(s.source)
        rejected = sum(j["status"] in (REJECT, SKIP) for j in jobs)
        prepared = sum(j["status"] == PREPARED for j in jobs)
        sent = len(
            {
                j["vacancy"]
                for j in jobs
                if j["status"] in (SENT, "Отказ", "Приглашение", "Отклик на HH.ru")
            }
        )
        errors = sum(j["status"] == ERROR for j in jobs)
        for w, val in zip(
            self.values,
            [
                len({j["vacancy"] for j in jobs}),
                sum(bool(j["assessment"]) for j in jobs),
                sum(bool(j["assessment"]) and j["status"] == PREPARED for j in jobs),
                sum(j["queued"] for j in jobs),
            ],
            strict=True,
        ):
            w.setText(str(val))
        self.extra.setText(
            f"Пропущено  {rejected}        •        Подготовлено  {prepared}        •        Отправлено  {sent}        •        Ошибки  {errors}"
        )
        while self.feed.count():
            self.feed.takeAt(0).widget().deleteLater()
        for event in win.db.events()[:5]:
            w = W.QWidget()
            h = box(w, True)
            h.addWidget(label(datetime.fromtimestamp(event["created"]).strftime("%H:%M"), "muted"))
            item = label()
            short(item, event["message"], 300)
            h.addWidget(item, 1)
            self.feed.addWidget(w)
        if not self.feed.count():
            self.feed.addWidget(label("События появятся после первого запуска.", "muted", True))
        self.update_status()

    def update_status(self):
        win = self.win
        info = win.latest
        short(self.state, "Пауза" if win.paused else info.stage, 480)
        hint = (
            "Попробуйте поиск на восьми вымышленных вакансиях."
            if win.s.source == DEMO
            else "Нажмите «Запустить», чтобы проверить подключения."
        )
        short(self.status, info.info or hint, 505)
        self.progress.setText(f"{info.done} / {info.total}")
        self.bar.setRange(0, max(info.total, 1))
        self.bar.setValue(info.done)
