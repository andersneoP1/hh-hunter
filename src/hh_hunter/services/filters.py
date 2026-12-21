"""Hard filters are authoritative even if the model recommends a job."""

from datetime import UTC, datetime, timedelta

import regex

from ..models import Assessment, Profile, Vacancy


def money_filter(p: Profile, v: Vacancy) -> str:
    if v.low is None and v.high is None:
        return "" if p.allow_missing else "Нет зарплаты"

    def norm(x):
        return x.upper().replace("RUB", "RUR")

    if p.pay_period != v.pay_period:
        return "Другой период оплаты"
    if norm(v.currency) != norm(p.currency):
        return "Другая валюта"
    if p.tax != "Любой" and v.gross is not (p.tax == "До налогов"):
        return "Налоговый статус зарплаты"
    floor = p.salary_min * (100 - p.tolerance) / 100
    cap = p.salary_max * (100 + p.tolerance) / 100 if p.salary_max else float("inf")
    if p.salary_mode == "Пересечение":
        ok = (v.high is None or v.high >= floor) and (v.low is None or v.low <= cap)
    elif p.salary_mode == "Вся вилка":
        ok = (not floor or (v.low is not None and v.low >= floor)) and (
            not p.salary_max or (v.high is not None and v.high <= cap)
        )
    else:
        bound = v.low if p.salary_mode == "Нижняя граница" else v.high
        ok = bound is not None and floor <= bound <= cap
    return "" if ok else "Вне диапазона зарплат"


def contains(p: Profile, word: str, text: str) -> bool:
    if p.match == "Регулярное выражение":
        return regex.search(word, text, 0 if p.case else regex.I, timeout=0.035) is not None
    if not p.case:
        word, text = word.casefold(), text.casefold()
    if p.match == "Точно":
        return word == text.strip()
    if p.match == "Целое слово":
        return bool(regex.search(r"(?<!\w)" + regex.escape(word) + r"(?!\w)", text, timeout=0.035))
    return word in text


def rules(p: Profile, v: Vacancy, a: Assessment | None = None) -> str:
    values = {
        "Название": v.title,
        "Описание": v.description,
        "Компания": v.company,
        "Навыки": " ".join(v.skills),
        "Город": v.city,
        "Зарплата от": v.low,
        "Зарплата до": v.high,
        "Балл ИИ": a.score if a else None,
    }
    for r in p.rules:
        if (r.field == "Балл ИИ") != bool(a):
            continue
        val = values[r.field]
        if val is None:
            return f"Не указано поле «{r.field}»"
        if isinstance(val, int):
            n = int(r.value)
            ok = {"≥": val >= n, "≤": val <= n, "равно": val == n}[r.op]
        else:
            needle, hay = r.value.casefold(), val.casefold()
            ok = {
                "содержит": needle in hay,
                "не содержит": needle not in hay,
                "равно": needle == hay,
            }[r.op]
        if not ok:
            return f"Правило {r.field.lower()} {r.op} {r.value}"
    return ""


def reject(p: Profile, v: Vacancy, *, short=False) -> str:
    """A missing field in a search snippet is not proof of a mismatch."""
    if v.archived:
        return "В архиве"
    if v.applied:
        return "Уже есть отклик"
    if p.tests and v.test:
        return "Есть тестовое задание"
    if p.agencies and v.agency:
        return "Кадровое агентство"
    if (
        p.days
        and v.published
        and v.published.astimezone(UTC) < datetime.now(UTC) - timedelta(days=p.days)
    ):
        return "Дата публикации"

    def overlap(target, actual):
        return bool({t.casefold() for t in target} & {x.casefold() for x in actual if x})

    names = [v.company, v.employer]
    if overlap(p.black, names):
        return "Компания в чёрном списке"
    if p.white and not overlap(p.white, names):
        return "Вне белого списка"
    if overlap(p.excluded_cities, [v.city, v.area]):
        return "Исключённый регион"
    for label, selected, actual in [
        ("Город", p.cities, [v.city, v.area]),
        ("Формат", p.formats, v.formats),
        ("Опыт", p.experiences, [v.experience]),
        ("Занятость", p.employment, v.employment),
        ("График", p.schedules, v.schedules),
    ]:
        if selected and (any(actual) or not short) and not overlap(selected, actual):
            return label
    if reason := money_filter(p, v):
        return reason
    try:
        if p.titles and not any(contains(p, x, v.title) for x in p.titles):
            return "Название должности"
        if short:
            return ""
        by_field = {
            "Название": [v.title],
            "Описание": [v.description],
            "Навыки": v.skills,
            "Требования": [v.requirement],
            "Обязанности": [v.responsibility],
        }
        texts = [t for f in p.fields for t in by_field.get(f, []) if t]

        def found(word):
            return any(contains(p, word, t) for t in texts)

        if any(found(x) for x in p.forbidden):
            return "Запрещённое слово"
        if p.mandatory and not (all if p.logic == "И" else any)(found(x) for x in p.mandatory):
            return "Нет обязательных слов"
        if any(not any(contains(p, x, t) for t in v.skills) for x in p.required_skills):
            return "Нет обязательного навыка"
        if any(contains(p, x, t) for x in p.unwanted_skills for t in v.skills):
            return "Исключённый навык"
    except TimeoutError:
        return "Слишком сложное выражение"
    return rules(p, v)


def verdict(p: Profile, v: Vacancy, a: Assessment) -> str:
    if reason := reject(p, v):
        return reason
    if a.hard_rejection_reasons:
        return "Критичное несоответствие"
    if a.score < p.threshold:
        return "Ниже порога ИИ"
    if not a.recommended:
        return "ИИ не рекомендует"
    return rules(p, v, a)
