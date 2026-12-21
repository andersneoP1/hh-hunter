import pytest
from pydantic import ValidationError

from hh_hunter.models import Assessment, Profile, Vacancy
from hh_hunter.services.filters import reject, verdict

job = Vacancy(
    id="1",
    title="Аналитик данных",
    skills=["SQL", "Python"],
    description="PostgreSQL",
    low=95000,
    high=130000,
    currency="RUR",
    gross=False,
    employer="10",
    company="Пример",
)


@pytest.mark.parametrize(
    "kw,ok",
    [
        ({"mandatory": ["sql", "python"]}, True),
        ({"mandatory": ["SQL", "R"], "match": "Целое слово"}, False),
        ({"mandatory": ["sql", "go"], "logic": "ИЛИ"}, True),
        ({"forbidden": ["SQL"]}, False),
        ({"mandatory": ["sql"], "case": True}, False),
        ({"titles": ["Аналитик"], "match": "Точно"}, False),
        ({"titles": ["^аналити[кч]"], "match": "Регулярное выражение"}, True),
        ({"salary_min": 100000}, True),
        ({"salary_min": 100000, "salary_mode": "Вся вилка"}, False),
        ({"salary_min": 100000, "salary_mode": "Нижняя граница", "tolerance": 5}, True),
        ({"salary_min": 131000}, False),
        ({"currency": "USD"}, False),
        ({"currency": "RUB"}, True),
        ({"tax": "До налогов"}, False),
        ({"tax": "На руки"}, True),
        ({"black": ["10"], "white": ["Пример"]}, False),
        ({"white": ["ПРИМЕР"]}, True),
        ({"white": ["11"]}, False),
        ({"required_skills": ["Go"]}, False),
        ({"unwanted_skills": ["SQL"]}, False),
        ({"rules": [{"field": "Зарплата от", "op": "≥", "value": "96000"}]}, False),
    ],
)
def test_filter(kw, ok):
    assert (not reject(Profile(name="p", **kw), job)) is ok


def test_missing():
    v = Vacancy(id="12", title="x")
    assert reject(Profile(name="x", allow_missing=False), v)
    assert not reject(Profile(name="x"), v)


def test_profile():
    with pytest.raises(ValidationError):
        Profile(name="a", match="Регулярное выражение", mandatory=["("])
    p = Profile(
        name="private", resume="private", prompt="private", template="private", queries=["QA"]
    )
    raw = p.portable().encode()
    q = Profile.load_profile(raw)
    assert b"private" not in raw and not q.enabled and q.id != p.id and q.queries == ["QA"]


def test_threshold():
    a = Assessment(
        score=75,
        recommended=True,
        confidence=0.5,
        summary="x",
        decision_reason="x",
        matched_skills=[],
        missing_skills=[],
        advantages=[],
        risks=[],
        hard_rejection_reasons=[],
    )
    p = Profile(name="x")
    assert not verdict(p, job, a)
    assert verdict(p, job, a.model_copy(update={"score": 74}))
    assert verdict(p, job, a.model_copy(update={"hard_rejection_reasons": ["нет"]}))
    assert verdict(Profile(name="x", black=["10"]), job, a)
