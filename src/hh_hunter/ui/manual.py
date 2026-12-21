"""A local collection for user-entered vacancies. No parsing or fetching web pages."""

import hashlib
import re

from pydantic import ValidationError
from PySide6 import QtWidgets as W

from ..models import Vacancy
from .widgets import box, btn, combo, label, row, scroll


def from_text(title, company, description, link="", **fields):
    title, description, link = title.strip(), description.strip(), link.strip()
    if not title or not description:
        raise ValueError("Нужны название вакансии и описание")
    if len(description) > 100000:
        raise ValueError("Допустимо до 100 000 знаков")
    if link:
        match = re.fullmatch(
            r"https://(?:[a-z0-9-]+\.)?hh\.ru/vacancy/([0-9]{1,20})/?(?:[?#].*)?", link
        )
        if not match:
            raise ValueError(
                "Проверьте ссылку вида https://hh.ru/vacancy/123 или оставьте поле пустым"
            )
        key = "local-" + match[1]
    else:
        text = "\n".join([title, company.strip(), description])
        key = "note-" + str(int.from_bytes(hashlib.sha256(text.encode()).digest()[:8]))
    return Vacancy(id=key, title=title, company=company, description=description, **fields)


class Paste(W.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Вакансия из текста")
        self.resize(690, min(745, parent.height() - 35))
        b = box(self, margin=18)
        b.addWidget(label("Локальная вакансия", "brand"))
        b.addWidget(
            label(
                "Откроется отдельная коллекция «Из текста» в тестовом режиме. Страница по ссылке не загружается. Для анализа используется активный профиль.",
                "muted",
                True,
            )
        )
        body = W.QWidget()
        b.addWidget(scroll(body), 1)
        form = W.QFormLayout(body)
        self.fields = {}
        for key, text in [
            ("title", "Вакансия *"),
            ("company", "Компания"),
            ("link", "Ссылка HH.ru"),
            ("description", "Описание *"),
            ("skills", "Навыки через «;»"),
            ("city", "Город"),
            ("formats", "Формат"),
            ("experience", "Опыт"),
            ("employment", "Занятость"),
            ("schedules", "График"),
            ("currency", "Валюта"),
        ]:
            w = W.QPlainTextEdit() if key == "description" else W.QLineEdit()
            if key == "description":
                w.setMinimumHeight(132)
            if key == "currency":
                w.setText("RUR")
            self.fields[key] = w
            form.addRow(text, w)
        self.low = W.QSpinBox()
        self.high = W.QSpinBox()
        for w in (self.low, self.high):
            w.setMaximum(10**9)
            w.setSpecialValueText("Не указано")
        self.tax = combo([("Неизвестно", None), ("На руки", False), ("До налогов", True)])
        form.addRow("В месяц", row(self.low, self.high, self.tax))
        self.info = label("", "accent", True)
        b.addWidget(self.info)
        b.addLayout(
            row(
                None, btn("Отмена", self.reject), btn("Сохранить и проверить", self.save, "primary")
            )
        )

    def save(self):
        data = {
            k: (w.toPlainText() if k == "description" else w.text()) for k, w in self.fields.items()
        }
        for k in ("skills", "formats", "employment", "schedules"):
            data[k] = [x.strip() for x in data[k].split(";") if x.strip()]
        try:
            if self.low.value() > self.high.value() and self.high.value():
                raise ValueError("Верхняя граница меньше нижней")
            self.job = from_text(
                **data,
                low=self.low.value() or None,
                high=self.high.value() or None,
                gross=self.tax.currentData(),
            )
        except ValidationError:
            self.info.setText("Проверьте название и заполненные поля")
            return
        except ValueError as e:
            self.info.setText(str(e))
            return
        self.accept()
