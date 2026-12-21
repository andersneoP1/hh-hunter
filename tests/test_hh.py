import sys

import httpx
import pytest

from hh_hunter.api.hh_client import HHClient, OAuth
from hh_hunter.api.transport import Access, Problem, RateLimit
from hh_hunter.api.vault import Vault
from hh_hunter.models import Profile


class FakeVault:
    def __init__(self):
        self.data = {
            "contact": "test@example.org",
            "access": "old",
            "refresh": "renew",
            "client_id": "test",
        }

    def read(self):
        return self.data.copy()

    def write(self, data):
        self.data = data


def client(callback):
    return HHClient(FakeVault(), transport=httpx.MockTransport(callback), interval=0)


def test_search():
    def handler(req):
        assert req.headers["HH-User-Agent"].endswith("(test@example.org)")
        assert req.method == "GET" and req.url.host == "api.hh.ru"
        item = {
            "id": "11",
            "name": "Dev",
            "salary": {"from": 10000, "currency": "RUR"},
            "snippet": {"requirement": "<b>SQL</b>"},
        }
        if req.url.path == "/vacancies":
            assert req.url.params.get_list("area") == ["1", "2"]
            return httpx.Response(200, json={"items": [item, item], "pages": 1})
        assert req.url.path == "/vacancies/11"
        return httpx.Response(
            200, json={**item, "description": "<p>Text</p>", "relations": ["got_response"]}
        )

    hh = client(handler)
    jobs = list(hh.search(Profile(name="x", queries=["dev", "python"], areas=["1", "2"])))
    assert len(jobs) == 1 and jobs[0].requirement == "SQL"
    full = hh.details(jobs[0])
    assert full.applied and full.description == "Text"


def test_limited():
    paths = []

    def handler(req):
        paths.append(req.url.path)
        return httpx.Response(429, headers={"Retry-After": "120"})

    with pytest.raises(RateLimit):
        client(handler).me()
    assert paths == ["/me"]


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_network(error):
    calls = []

    def handler(req):
        calls.append(req.method)
        raise error("not for logs")

    with pytest.raises(Problem) as e:
        client(handler).me()
    assert len(calls) == 2 and "not for logs" not in str(e.value)


def test_expired():
    def handler(req):
        if req.url.path == "/token":
            assert req.method == "POST" and b"grant_type=refresh_token" in req.content
            return httpx.Response(200, json={"access_token": "new", "refresh_token": "rotated"})
        if req.headers["Authorization"].endswith("old"):
            return httpx.Response(
                403, json={"errors": [{"type": "oauth", "value": "token_expired"}]}
            )
        return httpx.Response(200, json={"is_applicant": True})

    hh = client(handler)
    assert hh.me()["is_applicant"]
    assert hh.vault.read()["refresh"] == "rotated"


def test_oauth():
    oauth = OAuth("example")
    assert "code_challenge_method=S256" in oauth.url
    with pytest.raises(Access):
        oauth.code(oauth.redirect + "?state=bad&code=x")
    url = f"{oauth.redirect}?state={oauth.state}&code=x"
    assert oauth.code(url) == "x"
    with pytest.raises(Access):
        oauth.code(url)


def test_hypermedia():
    def handler(req):
        if req.url.path == "/me":
            return httpx.Response(
                200,
                json={
                    "is_applicant": True,
                    "resumes_url": "https://api.hh.ru/resumes/mine",
                    "negotiations_url": "https://example.org/",
                },
            )
        if req.url.path == "/resumes/mine":
            return httpx.Response(200, json={"items": [{"id": "abc"}]})
        assert req.url.path == "/resumes/abc"
        return httpx.Response(200, json={"title": "QA", "skill_set": ["SQL"]})

    hh = client(handler)
    assert hh.resumes()[0].skills == "SQL"
    with pytest.raises(Access):
        hh.history()


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI")
def test_dpapi(tmp_path):
    vault = Vault(tmp_path / "test.bin")
    vault.write({"test": "dummy-secret-text"})
    assert b"dummy-secret-text" not in vault.path.read_bytes()
    assert vault.read()["test"] == "dummy-secret-text"
    vault.clear()
    assert not vault.read()


def test_pay_period_and_app_token():
    from hh_hunter.api.hh_client import vacancy
    from hh_hunter.services.filters import reject

    hh = client(lambda r: httpx.Response(200, json={"is_application": True}))
    assert hh.check_search()["is_application"]
    with pytest.raises(Access):
        hh.resumes()
    with pytest.raises(Access):
        hh.get("https://example.org/")
    job = vacancy(
        {
            "id": "1",
            "name": "Dev",
            "salary_range": {"from": 1200, "currency": "RUR", "mode": {"id": "HOUR"}},
        }
    )
    assert reject(Profile(name="monthly"), job) == "Другой период оплаты"
    assert not reject(Profile(name="hourly", pay_period="HOUR"), job)
    assert job.salary.endswith("/ ч")
