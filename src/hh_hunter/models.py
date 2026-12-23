"""Validated, serializable configuration and local data. No OAuth fields."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import uuid4

import regex
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import MODEL, OLLAMA

Short = Annotated[str, Field(min_length=1, max_length=300)]
Words = Annotated[list[Short], Field(max_length=100)]
Percent = Annotated[int, Field(ge=0, le=100)]
Money = Annotated[int, Field(ge=0, le=10**9)]
DEFAULT_PROMPT = "Оцени соответствие вакансии профилю и фактам из резюме. Отметь риски и пробелы. При нехватке данных сообщи об этом."
DEFAULT_LETTER = "Здравствуйте!\n\nМеня заинтересовала вакансия «{vacancy}» в компании {company}. Буду рад обсудить, чем мой опыт может быть полезен вашей команде."
MANUAL = "Требует проверки"
PREPARED = "Отклик подготовлен"
SKIP = "Пропущено"
REJECT = "Не подходит"
SENT = "Отправлено вручную"
PENDING = "Ожидает проверки"
ERROR = "Ошибка"
UNKNOWN = "Результат неизвестен"
FINAL = (SENT, UNKNOWN, "Приглашение", "Отказ")
DEMO = "Демо"
LOCAL = "Из текста"
LIVE = "HH.ru"
TEST = "Тестовый"
SEMI = "Полуавтоматический"


def uid() -> str:
    return uuid4().hex


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Named(Model):
    id: str = Field(default_factory=uid, pattern="^[a-zA-Z0-9_-]{1,100}$")
    name: Short


class Resume(Named):
    text: str = Field("", max_length=200000)
    context: str = ""
    candidate: str = ""
    skills: str = ""
    experience: str = ""
    role: str = ""
    remote_id: str = ""
    status: str = "Локальное"

    def facts(self):
        return self.model_dump(
            include={"text", "context", "candidate", "skills", "experience", "role"}
        )


class Prompt(Named):
    text: Short | Annotated[str, Field(min_length=1, max_length=5000)] = DEFAULT_PROMPT


class Template(Named):
    mode: Literal["Без письма", "Текст", "Переменные", "ИИ"] = "Переменные"
    text: str = DEFAULT_LETTER
    style: str = "Деловой"
    formality: str = "Нейтрально"
    language: str = "Русский"
    length: int = Field(700, ge=100, le=5000)
    instructions: str = ""
    forbidden: Words = []
    required: Words = []
    variables: dict[Short, str] = {}


class Rule(Model):
    field: Literal[
        "Название",
        "Описание",
        "Компания",
        "Навыки",
        "Город",
        "Зарплата от",
        "Зарплата до",
        "Балл ИИ",
    ]
    op: Literal["содержит", "не содержит", "равно", "≥", "≤"]
    value: Short

    @model_validator(mode="after")
    def valid(self) -> Self:
        numeric = self.field in ("Зарплата от", "Зарплата до", "Балл ИИ")
        if numeric and (not self.value.isdecimal() or self.op not in ("≥", "≤", "равно")):
            raise ValueError("Для числового правила задайте целое число и сравнение ≥, ≤ или равно")
        if not numeric and self.op in ("≥", "≤"):
            raise ValueError("Для текста используйте содержит, не содержит или равно")
        return self


class Profile(Named):
    enabled: bool = True
    priority: int = Field(5, ge=0, le=100)
    queries: Words = []
    titles: Words = []
    mandatory: Words = []
    forbidden: Words = []
    fields: Words = ["Название", "Описание", "Навыки", "Обязанности", "Требования"]
    logic: Literal["И", "ИЛИ"] = "И"
    match: Literal["Часть слова", "Целое слово", "Точно", "Регулярное выражение"] = "Часть слова"
    case: bool = False
    pay_period: str = "MONTH"
    salary_min: Money = 0
    salary_max: Money = 0
    currency: str = Field("RUR", pattern="^[A-Za-z]{3}$")
    salary_mode: Literal["Пересечение", "Нижняя граница", "Верхняя граница", "Вся вилка"] = (
        "Пересечение"
    )
    tax: Literal["Любой", "На руки", "До налогов"] = "Любой"
    allow_missing: bool = True
    tolerance: Percent = 0
    areas: Words = []
    cities: Words = []
    excluded_cities: Words = []
    formats: Words = []
    experiences: Words = []
    employment: Words = []
    schedules: Words = []
    white: Words = []
    black: Words = []
    agencies: bool = False
    days: int = Field(0, ge=0, le=3650)
    sort: Literal["Как на сайте", "По свежести", "По зарплате", "По соответствию"] = "По свежести"
    tests: bool = False
    seen: bool = False
    processed: bool = True
    required_skills: Words = []
    unwanted_skills: Words = []
    exclusions: Words = []
    rules: list[Rule] = Field(default_factory=list, max_length=100)
    use_ai: bool = True
    threshold: Percent = 75
    resume: str = ""
    prompt: str = ""
    template: str = ""
    employer_limit: int = Field(1, ge=0, le=1000)
    employer_days: int = Field(30, ge=1, le=3650)
    profile_limit: int = Field(10, ge=1, le=1000)
    pages: int = Field(1, ge=1, le=20)
    per_page: int = Field(20, ge=1, le=100)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if any(not a.isascii() or not a.isdigit() for a in self.areas):
            raise ValueError("Для регионов нужны числовые коды из справочника HH.ru")
        if self.salary_max and self.salary_max < self.salary_min:
            raise ValueError("Максимум зарплаты меньше минимума")
        if not self.fields and (self.mandatory or self.forbidden):
            raise ValueError("Выберите поля поиска слов")
        if self.match == "Регулярное выражение":
            for word in (
                self.mandatory
                + self.forbidden
                + self.titles
                + self.required_skills
                + self.unwanted_skills
            ):
                try:
                    regex.compile(word)
                except regex.error as exc:
                    raise ValueError("Ошибка в регулярном выражении") from exc
        return self

    def portable(self) -> str:
        # No library data, local references, custom names or credentials.
        return self.model_copy(
            update={"name": "Импортированный профиль", "enabled": False}
        ).model_dump_json(exclude={"id", "resume", "prompt", "template"}, indent=2)

    @classmethod
    def load_profile(cls, raw: bytes) -> Self:
        if len(raw) > 250000:
            raise ValueError("Слишком большой файл профиля")
        return cls.model_validate_json(raw).model_copy(
            update={"id": uid(), "resume": "", "prompt": "", "template": "", "enabled": False}
        )


class Settings(Model):
    source: Literal["Демо", "HH.ru", "Из текста"] = DEMO
    mode: Literal["Тестовый", "Полуавтоматический"] = TEST
    theme: Literal["Тёмная", "Светлая"] = "Тёмная"
    model: Short = MODEL
    url: Short = OLLAMA
    timeout: int = Field(120, ge=5, le=600)
    temperature: float = Field(0.2, ge=0, le=2)
    context: int = Field(4096, ge=1024, le=65536)
    output: int = Field(650, ge=100, le=8000)
    description: int = Field(4500, ge=300, le=40000)
    reasoning: Literal["Выкл", "Вкл", "По умолчанию"] = "Выкл"
    keep_alive: str = Field("5m", pattern=r"^\d{1,5}[smh]$")
    fallback: bool = True
    cache: bool = True
    parallel: int = Field(1, ge=1, le=3)
    interval: float = Field(1, ge=0.25, le=60)
    repeat: int = Field(0, ge=0, le=1440)
    start_hour: int = Field(0, ge=0, le=23)
    end_hour: int = Field(24, ge=1, le=24)
    max_errors: int = Field(3, ge=1, le=20)
    daily_limit: int = Field(20, ge=1, le=1000)
    run_limit: int = Field(10, ge=1, le=1000)
    default_resume: str = ""
    active: str = ""
    onboarded: bool = False
    hidden: list[int] = [5, 6, 9, 10]


class Assessment(Model):
    model_config = ConfigDict(strict=True)
    score: Percent
    recommended: bool
    confidence: float = Field(ge=0, le=1)
    summary: Short | Annotated[str, Field(min_length=1, max_length=3000)]
    matched_skills: Words
    missing_skills: Words
    advantages: Words
    risks: Words
    hard_rejection_reasons: Words
    decision_reason: str = Field(min_length=1, max_length=3000)


class Vacancy(Model):
    id: str = Field(pattern=r"^(demo-|note-|local-)?[0-9]{1,20}$")
    title: Short
    company: str = ""
    employer: str = ""
    agency: bool = False
    city: str = ""
    area: str = ""
    low: Money | None = None
    high: Money | None = None
    currency: str = ""
    gross: bool | None = None
    formats: list[str] = []
    experience: str = ""
    employment: list[str] = []
    schedules: list[str] = []
    published: datetime | None = None
    pay_period: str = "MONTH"
    archived: bool = False
    applied: bool = False
    test: bool = False
    description: str = ""
    requirement: str = ""
    responsibility: str = ""
    skills: list[str] = []

    @property
    def source(self):
        if self.id.startswith(("note-", "local-")):
            return LOCAL
        return DEMO if self.id.startswith("demo-") else LIVE

    @property
    def employer_key(self):
        return self.employer or self.company.casefold() or self.id

    @property
    def url(self):
        if self.id.startswith("local-"):
            return f"https://hh.ru/vacancy/{self.id[6:]}"
        return f"https://hh.ru/vacancy/{self.id}" if self.source == LIVE else ""

    @property
    def salary(self):
        lo, hi = self.low, self.high
        if lo is None and hi is None:
            return "Не указана"
        base = (
            f"{lo:,}–{hi:,}"
            if lo is not None and hi is not None
            else f"от {lo:,}"
            if lo is not None
            else f"до {hi:,}"
        )
        return (
            base.replace(",", "\u202f")
            + " "
            + ("₽" if self.currency in ("RUR", "RUB") else self.currency)
            + {
                "MONTH": "",
                "SHIFT": " / смена",
                "HOUR": " / ч",
                "SERVICE": " / услуга",
                "FLY_IN_FLY_OUT": " / вахта",
            }.get(self.pay_period, " / " + self.pay_period)
        )
