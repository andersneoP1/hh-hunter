"""HH.ru reads through API Anything's learned website operations."""

import html
import re
import time

from api_anything import ApiAnythingError, Client
from pydantic import ValidationError

from ..models import Profile, Resume, Vacancy
from .anything import runtime_options
from .transport import Access, Control, Missing, Problem, RateLimit


def salary(text):
    text = re.sub(r"[\s\u00a0\u202f]+", " ", text or "").strip()
    amounts = [int(x.replace(" ", "")) for x in re.findall(r"\d[\d ]*\d|\d", text)]
    currencies = [
        ("₽", "RUR"),
        ("руб", "RUR"),
        ("$", "USD"),
        ("€", "EUR"),
        ("₸", "KZT"),
        ("Br", "BYR"),
    ]
    currency = next((v for k, v in currencies if k in text), "")
    low = high = None
    if amounts and currency:
        if len(amounts) >= 2:
            low, high = amounts[:2]
        elif text.startswith("до "):
            high = amounts[0]
        else:
            low = amounts[0]
    gross = True if "до вычета" in text else False if "на руки" in text else None
    periods = [
        ("час", "HOUR"),
        ("смен", "SHIFT"),
        ("недел", "WEEK"),
        ("день", "DAY"),
        ("год", "YEAR"),
    ]
    period = next((v for k, v in periods if k in text), "MONTH")
    return dict(low=low, high=high, currency=currency, gross=gross, pay_period=period)


def vacancy(data, vid=None):
    try:
        if "name" in data:
            return website_vacancy(data)
        experience = data.get("experience", "").removeprefix("Опыт ")
        experience = {
            "1–3 года": "От 1 года до 3 лет",
            "1-3 года": "От 1 года до 3 лет",
            "3–6 лет": "От 3 до 6 лет",
            "3-6 лет": "От 3 до 6 лет",
            "более 6 лет": "Более 6 лет",
        }.get(experience, experience)
        formats = data.get("workFormats", "").casefold()
        employment = data.get("employment", "").replace("Тип занятости", "").strip()
        return Vacancy(
            id=str(data.get("vacancyId") or vid or ""),
            title=data["title"],
            company=data.get("employer", ""),
            city=data.get("address", "").split(",")[0],
            experience=experience,
            employment=[employment] if employment else [],
            formats=[
                v
                for k, v in [
                    ("гибрид", "Гибрид"),
                    ("удал", "Удалённо"),
                    ("офис", "На месте работодателя"),
                ]
                if k in formats
            ],
            description=data.get("description", ""),
            skills=data.get("skills") or [],
            **salary(data.get("salary")),
        )
    except (TypeError, KeyError, AttributeError, ValidationError, ValueError):
        raise Problem("API Anything · Некорректная карточка HH.ru") from None


def website_vacancy(data):
    company = data.get("company") or {}
    area = data.get("area") or {}
    pay = data.get("compensation") or {}

    def values(field, nested):
        result = []
        for item in data.get(field) or []:
            result.extend(item.get(nested, []) if isinstance(item, dict) else [item])
        return result

    def translated(codes, mapping):
        return [mapping.get(x, x) for x in codes]

    formats = {
        "ON_SITE": "На месте работодателя",
        "HYBRID": "Гибрид",
        "REMOTE": "Удалённо",
        "FIELD_WORK": "Разъездной",
    }
    employment = {
        "FULL": "Полная занятость",
        "PART": "Частичная занятость",
        "PROJECT": "Подработка",
        "FLY_IN_FLY_OUT": "Вахта",
    }
    experience = {
        "noExperience": "Нет опыта",
        "between1And3": "От 1 года до 3 лет",
        "between3And6": "От 3 до 6 лет",
        "moreThan6": "Более 6 лет",
    }
    schedules = {
        "FIVE_ON_TWO_OFF": "5/2",
        "SIX_ON_ONE_OFF": "6/1",
        "TWO_ON_TWO_OFF": "2/2",
        "OTHER": "Другое",
        "FLEXIBLE": "Свободный",
        "WEEKEND": "По выходным",
    }
    for code, text in [
        ("FOUR_ON_FOUR_OFF", "4/4"),
        ("FOUR_ON_THREE_OFF", "4/3"),
        ("FOUR_ON_TWO_OFF", "4/2"),
        ("THREE_ON_THREE_OFF", "3/3"),
        ("THREE_ON_TWO_OFF", "3/2"),
        ("TWO_ON_ONE_OFF", "2/1"),
        ("ONE_ON_THREE_OFF", "1/3"),
        ("ONE_ON_TWO_OFF", "1/2"),
    ]:
        schedules[code] = text
    description = re.sub(
        r"</?(?:p|li|br|div)\b[^>]*>", "\n", data.get("description") or "", flags=re.I
    )
    publication = data.get("publicationTimeIso") or (data.get("publicationTime") or {}).get("$")
    return Vacancy(
        id=str(data["vacancyId"]),
        title=data["name"],
        company=company.get("visibleName") or company.get("name", ""),
        employer=str(company.get("id") or ""),
        agency=(company.get("category") or company.get("@category")) == "AGENCY",
        city=area.get("name", ""),
        area=str(area.get("id") or area.get("@id") or ""),
        low=pay.get("from"),
        high=pay.get("to"),
        currency=pay.get("currencyCode") or "",
        gross=pay.get("gross"),
        pay_period=pay.get("mode") or "MONTH",
        published=publication,
        archived=bool(
            (data.get("status") or {}).get("archived") or data.get("closedForApplicants")
        ),
        test=bool(data.get("userTestPresent")),
        applied=bool(set(data.get("userLabels") or []) & {"response", "invitation", "rejection"}),
        experience=experience.get(data.get("workExperience"), ""),
        formats=translated(values("workFormats", "workFormatsElement"), formats),
        employment=translated([data["employmentForm"]], employment)
        if data.get("employmentForm")
        else [],
        schedules=translated(values("workScheduleByDays", "workScheduleByDaysElement"), schedules),
        description=html.unescape(re.sub(r"<[^>]*>", "", description)).strip(),
        skills=[
            s.get("name", "") if isinstance(s, dict) else s for s in data.get("keySkills") or []
        ],
    )


class HHClient:
    def __init__(
        self, context=None, store=None, control=None, interval=1, *, client=None, writes=False
    ):
        # The first positional argument is retained for existing pipeline factories.
        self.control = control or Control()
        self.interval = interval
        self.client = client
        self.data = store.path.parent if store else None
        self.writes = writes
        self.build = ""

    def connect(self):
        self.control.check()
        if self.client is None:
            try:
                self.client = Client.start(
                    timeout=45, **runtime_options(self.data, writes=self.writes)
                )
            except (ApiAnythingError, OSError):
                raise Access(
                    "API Anything · Не удалось запустить сервер. Проверьте Node.js 22.13+ и сеть"
                ) from None
        return self.client

    def close(self):
        if self.client:
            self.client.close()
            self.client = None

    def call(self, operation, args):
        if operation in {"searchVacancies", "getVacancy", "dictionaries"}:
            if not self.build:
                build = self.call("buildInfo", {})
                if not isinstance(build, str) or not re.fullmatch(
                    r"[0-9]+(?:\.[0-9]+){2,4}", build
                ):
                    raise Problem("API Anything · Не получена версия интерфейса HH.ru")
                self.build = build
            args = {**args, "build": self.build}
        self.control.check()
        self.control.wait(self.interval)
        try:
            result = self.connect().call("hh", operation, args, wait=False, max_chars=200000)
            deadline = time.monotonic() + 45
            while result.klass == "pending" and result.get("job"):
                if time.monotonic() >= deadline:
                    break
                self.control.wait(0.25)
                result = self.client.job(result.job)
            self.control.check()
        except ApiAnythingError:
            raise Problem("API Anything · Ошибка соединения с локальным сервером") from None
        if not result.ok:
            if result.klass == "auth":
                raise Access("API Anything · Войдите на HH.ru через «Подключить HH.ru»")
            if result.klass == "rate":
                raise RateLimit("HH.ru ограничил запросы. Повторите поиск позже")
            if result.klass == "pending":
                raise Problem("API Anything · Операция ещё выполняется. Повторите проверку позже")
            if result.klass == "blocked":
                raise Access("HH.ru · Подтвердите вход или CAPTCHA в окне API Anything")
            raise Problem(
                "API Anything · Операция HH.ru не выполнена. Проверьте спецификацию сайта"
            )
        if result.get("more"):
            raise Problem("API Anything · Ответ обрезан; результат не сохранён")
        return result.data

    def check_search(self):
        try:
            client = self.connect()
            health = client.health()
            operations = client.operations("hh")
        except ApiAnythingError:
            raise Access("API Anything · Не удалось проверить операции HH.ru") from None
        names = {op.get("name") for op in operations.get("operations", [])}
        if not health.get("ok") or not {"searchVacancies", "getVacancy"} <= names:
            raise Access("API Anything · Сервер или спецификация HH.ru недоступны")
        return {"website": True, "version": health.get("version", "")}

    def search(self, p: Profile):
        seen = set()
        for query in p.queries or [""]:
            for area in p.areas or ["113"]:
                for page in range(p.pages):
                    data = self.call(
                        "searchVacancies",
                        {
                            "text": query,
                            "area": area,
                            "page": page,
                            "perPage": p.per_page,
                            "orderBy": {
                                "Как на сайте": "relevance",
                                "По свежести": "publication_time",
                                "По зарплате": "salary_desc",
                                "По соответствию": "relevance",
                            }[p.sort],
                            "period": str(p.days if p.days in (0, 1, 3, 7) else 0),
                        },
                    )
                    rows = data.get("vacancies") if isinstance(data, dict) else data
                    if not isinstance(rows, list):
                        raise Problem("API Anything · Некорректная выдача HH.ru")
                    for item in rows[: p.per_page]:
                        v = vacancy(item)
                        if v.id not in seen:
                            seen.add(v.id)
                            yield v
                    if len(rows) < p.per_page or (
                        isinstance(data, dict)
                        and (data.get("paging", {}).get("next") or {}).get("disabled", True)
                    ):
                        break

    def details(self, v):
        if not v.id.isdecimal():
            raise Problem("Неверный код вакансии")
        data = self.call("getVacancy", {"vacancyId": v.id})
        if not data:
            raise Missing("HH.ru · Карточка вакансии недоступна")
        if isinstance(data, dict):
            if not isinstance(data.get("vacancy"), dict):
                raise Problem("API Anything · Некорректная карточка HH.ru")
            full = vacancy(data["vacancy"])
            if full.id != v.id:
                raise Problem("API Anything · Идентификаторы вакансий различаются")
            return full.model_copy(
                update={
                    "requirement": v.requirement,
                    "responsibility": v.responsibility,
                    "test": v.test,
                    "applied": v.applied or full.applied,
                }
            )
        if not isinstance(data, list) or len(data) != 1:
            raise Problem("API Anything · Некорректная карточка HH.ru")
        full = vacancy(data[0], v.id)
        updates = {"requirement": v.requirement, "responsibility": v.responsibility}
        if not data[0].get("salary"):
            updates.update(
                {k: getattr(v, k) for k in ("low", "high", "gross", "currency", "pay_period")}
            )
        if not full.city:
            updates["city"] = v.city
        return full.model_copy(update=updates)

    def resumes(self):
        rows = self.call("listResumes", {})
        if not isinstance(rows, list):
            raise Problem("API Anything · Некорректный список резюме")
        result = []
        for row in rows:
            rid = row.get("resumeId", "") if isinstance(row, dict) else ""
            if not re.fullmatch(r"[a-zA-Z0-9]{1,90}", rid):
                raise Problem("API Anything · Не получен идентификатор резюме")
            data = self.call("getResume", {"resumeId": rid})
            try:
                if not isinstance(data, list) or len(data) != 1 or not data[0].get("text"):
                    raise ValueError
                item = data[0]
                title = item.get("title") or row["title"]
                result.append(
                    Resume(
                        id="hh_" + rid,
                        remote_id=rid,
                        name=title,
                        role=title,
                        text=item["text"],
                        skills=", ".join(item.get("skills") or []),
                        status="HH.ru · API Anything",
                    )
                )
            except (ValueError, KeyError, TypeError, ValidationError):
                raise Problem("API Anything · Не удалось прочитать резюме HH.ru") from None
        return result

    def history(self):
        rows = self.call("getHistory", {})
        if not isinstance(rows, list):
            raise Problem("API Anything · Некорректная история откликов")
        result = []
        for row in rows:
            vid = row.get("vacancyId", "") if isinstance(row, dict) else ""
            if not re.fullmatch(r"\d{1,20}", str(vid)):
                raise Problem("API Anything · Не получен идентификатор вакансии в истории")
            tag = row.get("stateTag", "")
            state = (
                "invitation"
                if any(x in tag for x in ("interview", "invitation", "hired"))
                else ("discard" if any(x in tag for x in ("discard", "reject")) else "response")
            )
            result.append((str(vid), state))
        return result

    def dictionaries(self):
        data = self.call("dictionaries", {})
        if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
            raise Problem("API Anything · Некорректные справочники HH.ru")
        result = {}
        for key in ("areas", "formats", "experiences", "employment", "schedules"):
            groups = data.get(key, {})
            labels = {
                code: value["title"].replace("\u00a0", " ")
                for code, value in groups.items()
                if value.get("title")
            }
            result[key] = labels if key == "areas" else list(labels.values())
        return result

    def application_status(self, v, r, letter):
        if not r or not r.remote_id:
            raise Problem("Для отправки выберите резюме, загруженное с HH.ru")
        data = self.call("responseStatus", {"vacancyId": v.id})
        if not isinstance(data, dict) or not isinstance(data.get("responseStatus"), dict):
            raise Problem("API Anything · Не получены условия отклика")
        status = data["responseStatus"]
        if status.get("alreadyApplied"):
            raise Problem("На эту вакансию уже есть отклик на HH.ru")
        if status.get("responseImpossible") or (status.get("test") or {}).get("hasTests"):
            raise Problem("HH.ru требует ручной проверки условий или тестового задания")
        if (data.get("relocationWarning") or {}).get("show") or (
            data.get("countriesProfileVisibilityAgreement") or {}
        ).get("show"):
            raise Problem("HH.ru требует отдельного подтверждения региона или видимости резюме")
        records = status.get("resumes") or {}
        record = next((x for x in records.values() if x.get("hash") == r.remote_id), None)
        if not record or record.get("forbidden") or record.get("isIncomplete"):
            raise Problem("Выбранное резюме недоступно для отклика или не заполнено")
        if len(letter) > status.get("letterMaxLength", 10000):
            raise Problem("Письмо превышает допустимую длину HH.ru")
        return status

    def submit(self, v, r, letter, *, confirmed=False):
        if not confirmed or not self.writes:
            raise Problem("Отправка требует подтверждения в полуавтоматическом режиме")
        self.application_status(v, r, letter)
        self.control.check()
        try:
            result = self.connect().write(
                "hh",
                "sendResponse",
                {
                    "vacancyId": v.id,
                    "resumeId": r.remote_id,
                    "letter": letter,
                },
                idempotency_key="hh-hunter-" + v.id,
            )
        except ApiAnythingError:
            raise Problem(
                "Результат отправки неизвестен. Сверьте историю HH.ru перед новым действием"
            ) from None
        if not result.ok:
            raise Problem(
                "API Anything не подтвердил отправку. Сверьте историю HH.ru перед новым действием"
            )
        # A 2xx reply alone is not delivery proof. Read back the account's history.
        if not any(vid == v.id for vid, _ in self.history()):
            raise Problem("Отклик ещё не найден в истории HH.ru. Результат оставлен неизвестным")
        return True
