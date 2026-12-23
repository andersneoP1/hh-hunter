import pytest
from api_anything import Result, ServerUnavailable

from hh_hunter.api.hh_client import HHClient, salary, vacancy
from hh_hunter.api.transport import Access, Control, Missing, Problem, RateLimit, Stopped
from hh_hunter.models import Profile, Resume


class FakeClient:
    def __init__(self, responses=None):
        self.responses = {"buildInfo": {"ok": True, "data": "26.52.1.4"}, **(responses or {})}
        self.calls = []
        self.closed = False

    def call(self, site, op, args, **kwargs):
        if op != "buildInfo":
            self.calls.append((site, op, args))
        result = self.responses[op]
        if isinstance(result, Exception):
            raise result
        return Result(result)

    def health(self):
        return {"ok": True, "version": "0.8.0"}

    def operations(self, site):
        assert site == "hh"
        return {"operations": [{"name": "searchVacancies"}, {"name": "getVacancy"}]}

    def close(self):
        self.closed = True

    def write(self, site, op, args, **kwargs):
        self.calls.append((site, op, args))
        assert kwargs["idempotency_key"] == "hh-hunter-11"
        response = self.responses["write"]
        if isinstance(response, Exception):
            raise response
        return Result(response)


def test_search_and_details_without_oauth():
    class UnreadableVault:
        def read(self):
            pytest.fail("OAuth must never be read")

    api = FakeClient(
        {
            "searchVacancies": {
                "ok": True,
                "data": [
                    {
                        "vacancyId": "11",
                        "title": "Dev",
                        "employer": "Example",
                        "address": "Москва",
                        "salary": "от 100 000 ₽ за месяц, на руки",
                    },
                    {"vacancyId": "11", "title": "Dev"},
                ],
            },
            "getVacancy": {
                "ok": True,
                "data": [
                    {"title": "Dev", "employer": "Example", "description": "SQL", "skills": ["SQL"]}
                ],
            },
        }
    )
    hh = HHClient(UnreadableVault(), client=api, interval=0)
    assert hh.check_search()["website"]
    jobs = list(hh.search(Profile(name="x", queries=["python", "dev"], areas=["1", "2"])))
    assert len(jobs) == 1 and len(api.calls) == 4
    assert api.calls[0] == (
        "hh",
        "searchVacancies",
        {
            "text": "python",
            "area": "1",
            "page": 0,
            "perPage": 20,
            "orderBy": "publication_time",
            "period": "0",
            "build": "26.52.1.4",
        },
    )
    full = hh.details(jobs[0])
    assert full.description == "SQL" and full.skills == ["SQL"]
    assert full.low == 100000 and full.gross is False and full.city == "Москва"
    hh.close()
    assert api.closed


@pytest.mark.parametrize(
    "text,low,high,currency,period,gross",
    [
        ("от 110 000 ₽ за месяц, до вычета налогов", 110000, None, "RUR", "MONTH", True),
        ("400 000 – 600 000 ₽ за месяц, на руки", 400000, 600000, "RUR", "MONTH", False),
        ("до 200\u00a0000 ₽ за месяц, на руки", None, 200000, "RUR", "MONTH", False),
        ("от 1 200 ₽ за час", 1200, None, "RUR", "HOUR", None),
        (None, None, None, "", "MONTH", None),
    ],
)
def test_salary(text, low, high, currency, period, gross):
    assert salary(text) == dict(
        low=low, high=high, currency=currency, pay_period=period, gross=gross
    )


@pytest.mark.parametrize(
    "klass,error",
    [
        ("rate", RateLimit),
        ("auth", Access),
        ("blocked", Access),
        ("drift", Problem),
        ("pending", Problem),
    ],
)
def test_errors_are_localised_without_response_secrets(klass, error):
    api = FakeClient(
        {"searchVacancies": {"ok": False, "class": klass, "reason": "private-cookie-value"}}
    )
    with pytest.raises(error) as caught:
        list(HHClient(client=api, interval=0).search(Profile(name="x")))
    assert "private-cookie-value" not in str(caught.value)
    assert len(api.calls) == 1


def test_network_and_cancellation():
    api = FakeClient({"searchVacancies": ServerUnavailable("private-token")})
    with pytest.raises(Problem, match="локальным сервером"):
        list(HHClient(client=api, interval=0).search(Profile(name="x")))
    control = Control()
    control.stopped.set()
    with pytest.raises(Stopped):
        HHClient(client=api, control=control).check_search()


def test_paging_and_filter_params():
    api = FakeClient(
        {
            "searchVacancies": {
                "ok": True,
                "data": {
                    "vacancies": [{"vacancyId": "11", "name": "Dev"}],
                    "paging": {"next": {"page": 1, "disabled": False}},
                },
            }
        }
    )
    profile = Profile(name="x", pages=2, per_page=1, days=3, sort="По зарплате")
    jobs = list(HHClient(client=api, interval=0).search(profile))
    assert len(jobs) == 1
    assert [args["page"] for _, _, args in api.calls] == [0, 1]
    assert api.calls[0][2]["orderBy"] == "salary_desc"
    assert api.calls[0][2]["period"] == "3"


def test_bad_details_and_private_operations():
    api = FakeClient({"getVacancy": {"ok": True, "data": []}})
    hh = HHClient(client=api, interval=0)
    with pytest.raises(Missing):
        hh.details(vacancy({"vacancyId": "11", "title": "Dev"}))
    assert len(api.calls) == 1


def test_private_reads_use_website_operations():
    api = FakeClient(
        {
            "listResumes": {"ok": True, "data": [{"resumeId": "abc123", "title": "QA"}]},
            "getResume": {
                "ok": True,
                "data": [{"title": "QA", "text": "SQL and tests", "skills": ["SQL"]}],
            },
            "getHistory": {
                "ok": True,
                "data": [
                    {"vacancyId": "11", "stateTag": "negotiations-item-interview"},
                    {"vacancyId": "12", "stateTag": "negotiations-item-not-viewed"},
                ],
            },
        }
    )
    hh = HHClient(client=api, interval=0)
    resume = hh.resumes()[0]
    assert resume.remote_id == "abc123" and resume.skills == "SQL"
    assert resume.text == "SQL and tests"
    assert hh.history() == [("11", "invitation"), ("12", "response")]
    assert api.calls[1] == ("hh", "getResume", {"resumeId": "abc123"})


def test_partial_history_is_not_reported_as_success():
    api = FakeClient({"getHistory": {"ok": True, "data": [{"stateTag": "not-viewed"}]}})
    with pytest.raises(Problem, match="идентификатор"):
        HHClient(client=api, interval=0).history()


def test_native_website_card_preserves_filter_fields():
    v = vacancy(
        {
            "vacancyId": 123,
            "name": "Dev",
            "company": {"id": 8, "name": "Example"},
            "compensation": {
                "from": 1200,
                "to": 1800,
                "currencyCode": "RUR",
                "mode": "HOUR",
                "gross": False,
            },
            "area": {"@id": 1, "name": "Москва"},
            "publicationTime": {"$": "2026-12-20T12:00:00+03:00"},
            "workFormats": [{"workFormatsElement": ["REMOTE"]}],
            "workScheduleByDays": [{"workScheduleByDaysElement": ["FIVE_ON_TWO_OFF"]}],
            "employmentForm": "FULL",
            "workExperience": "between1And3",
            "userTestPresent": True,
            "description": "<p>SQL &amp; Python</p>",
            "keySkills": ["SQL"],
        }
    )
    assert v.id == "123" and v.employer == "8" and v.area == "1"
    assert v.low == 1200 and v.high == 1800 and v.pay_period == "HOUR" and v.gross is False
    assert v.formats == ["Удалённо"] and v.schedules == ["5/2"]
    assert v.employment == ["Полная занятость"] and v.experience == "От 1 года до 3 лет"
    assert v.published and v.test and v.description == "SQL & Python" and v.skills == ["SQL"]


def test_dictionaries_and_build_validation():
    api = FakeClient(
        {
            "dictionaries": {
                "ok": True,
                "data": {
                    "areas": {"1": {"title": "Москва"}},
                    "formats": {"ON_SITE": {"title": "На\u00a0месте работодателя"}},
                    "experiences": {},
                    "employment": {},
                    "schedules": {},
                },
            }
        }
    )
    hh = HHClient(client=api, interval=0)
    refs = hh.dictionaries()
    assert refs["areas"] == {"1": "Москва"} and refs["formats"] == ["На месте работодателя"]
    api.responses["buildInfo"] = {"ok": True, "data": "untrusted input"}
    hh.build = ""
    before = len(api.calls)
    with pytest.raises(Problem, match="версия"):
        hh.dictionaries()
    assert len(api.calls) == before


def application_client(**changes):
    status = {
        "alreadyApplied": False,
        "responseImpossible": False,
        "test": {"hasTests": False},
        "letterMaxLength": 100,
        "resumes": {"123": {"hash": "fakeResume", "forbidden": False, "isIncomplete": False}},
    }
    status.update(changes)
    api = FakeClient(
        {
            "responseStatus": {"ok": True, "data": {"responseStatus": status}},
            "write": {"ok": True, "data": {}},
            "getHistory": {"ok": True, "data": [{"vacancyId": "11", "stateTag": "not-viewed"}]},
        }
    )
    return HHClient(client=api, interval=0, writes=True), api


def test_submission_requires_confirmation_and_readback():
    hh, api = application_client()
    v = vacancy({"vacancyId": "11", "title": "Dev"})
    r = Resume(name="Test resume", remote_id="fakeResume")
    with pytest.raises(Problem, match="подтверждения"):
        hh.submit(v, r, "letter")
    assert not api.calls
    assert hh.submit(v, r, "letter", confirmed=True)
    assert [op for _, op, _ in api.calls] == ["responseStatus", "sendResponse", "getHistory"]
    assert api.calls[1][2] == {"vacancyId": "11", "resumeId": "fakeResume", "letter": "letter"}


@pytest.mark.parametrize(
    "changes",
    [
        {"alreadyApplied": True},
        {"responseImpossible": True},
        {"test": {"hasTests": True}},
        {"resumes": {}},
        {"letterMaxLength": 1},
    ],
)
def test_failed_preflight_never_writes(changes):
    hh, api = application_client(**changes)
    with pytest.raises(Problem):
        hh.submit(
            vacancy({"vacancyId": "11", "title": "Dev"}),
            Resume(name="Test", remote_id="fakeResume"),
            "letter",
            confirmed=True,
        )
    assert [op for _, op, _ in api.calls] == ["responseStatus"]


def test_ambiguous_submission_is_not_retried_or_claimed_successful():
    hh, api = application_client()
    api.responses["write"] = ServerUnavailable("private token")
    v = vacancy({"vacancyId": "11", "title": "Dev"})
    r = Resume(name="Test", remote_id="fakeResume")
    with pytest.raises(Problem, match="неизвестен"):
        hh.submit(v, r, "letter", confirmed=True)
    assert [op for _, op, _ in api.calls].count("sendResponse") == 1
    api.responses["write"] = {"ok": True, "data": {}}
    api.responses["getHistory"] = {"ok": True, "data": []}
    with pytest.raises(Problem, match="неизвестным"):
        hh.submit(v, r, "letter", confirmed=True)
