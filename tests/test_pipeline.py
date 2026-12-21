import httpx
import pytest

from hh_hunter.api.transport import Control, Problem, Stopped
from hh_hunter.database import Store
from hh_hunter.models import DEMO, MANUAL, PREPARED, Assessment, Profile
from hh_hunter.services.pipeline import Pipeline


class AI:
    def __init__(self, *args):
        pass

    def close(self):
        pass

    def ensure(self):
        pass

    def assess(self, *args):
        return Assessment(
            score=87,
            recommended=True,
            confidence=0.5,
            summary="x",
            decision_reason="x",
            matched_skills=[],
            missing_skills=[],
            advantages=[],
            risks=[],
            hard_rejection_reasons=[],
        ), 0.2


class Offline(AI):
    def ensure(self):
        raise Problem("Ollama · Нет подключения")


def test_pipeline(tmp_path, monkeypatch):
    def no_network(self, *args, **kwargs):
        pytest.fail("No network allowed")

    monkeypatch.setattr(httpx.Client, "send", no_network)
    db = Store(tmp_path / "db")
    p = Profile(name="x", mandatory=["SQL"])
    db.save(p)
    for _ in range(2):
        Pipeline(db, None, Control(), ai_factory=AI).run([p])
    jobs = db.jobs(DEMO)
    assert len(jobs) == 8
    assert {j["v"].title for j in jobs if j["status"] == PREPARED and j["letter"]} == {
        "Аналитик данных",
        "Бизнес-аналитик",
        "Системный аналитик",
        "Python-разработчик",
    }
    assert not db.jobs("HH.ru")


def test_stop(tmp_path):
    db = Store(tmp_path / "db")
    c = Control()

    def stop(progress):
        if progress.done == 1:
            c.stopped.set()

    with pytest.raises(Stopped):
        Pipeline(db, None, c, stop, ai_factory=AI).run([db.items(Profile)[0]])
    assert len(db.jobs(DEMO)) == 1


def test_missing_ai(tmp_path):
    db = Store(tmp_path / "db")
    Pipeline(db, None, Control(), ai_factory=Offline).run([db.items(Profile)[0]])
    assert all(j["status"] == MANUAL and not j["queued"] for j in db.jobs(DEMO))
    db.save(db.settings().model_copy(update={"fallback": False}))
    with pytest.raises(Problem):
        Pipeline(db, None, Control(), ai_factory=Offline).run([db.items(Profile)[0]])


def test_pasted(tmp_path, monkeypatch):
    from hh_hunter.models import LIVE, LOCAL
    from hh_hunter.ui.manual import from_text

    def guard(*args, **kwargs):
        pytest.fail("unexpected network")

    monkeypatch.setattr(httpx.Client, "send", guard)
    db = Store(tmp_path / "db")
    db.save(db.settings().model_copy(update={"source": LOCAL}))
    p = db.items(Profile)[0]
    with pytest.raises(ValueError):
        from_text("test", "test", "QA", "https://example.org/vacancy/42")
    v = from_text("Test", "Example", "QA", "https://kazan.hh.ru/vacancy/42?from=feed")
    assert v.url == "https://hh.ru/vacancy/42" and v.source == LOCAL
    assert from_text("Test", "Example", "QA").url == ""
    key = db.register(v, p, "", "paste")
    Pipeline(db, None, Control(), ai_factory=AI).run([p], [db.job(key)])
    assert db.job(key)["queued"] and not db.jobs(LIVE) and not db.jobs(DEMO)


def test_changed_rules_and_overview(tmp_path):
    db = Store(tmp_path / "db")
    p = Profile(name="p", titles=["Python"])
    db.save(p)
    Pipeline(db, None, Control(), ai_factory=AI).run([p])
    assert db.overview(DEMO)["queued"] == 1
    p.threshold = 99
    Pipeline(db, None, Control(), ai_factory=AI).run([p])
    counts = db.overview(DEMO)
    assert counts["queued"] == 0 and counts["skipped"] == 8 and counts["total"] == 8
    assert len(db.jobs(DEMO)) == 8


def test_pause_and_stop():
    import threading

    c = Control()
    c.paused.set()
    exited = threading.Event()

    def task():
        try:
            c.check()
        except Stopped:
            exited.set()

    worker = threading.Thread(target=task)
    worker.start()
    assert not exited.wait(0.1)
    c.stopped.set()
    worker.join(timeout=2)
    assert exited.is_set()


def test_authenticated_hh_read_only_pipeline(tmp_path):
    from hh_hunter.api.hh_client import HHClient
    from hh_hunter.models import LIVE, TEST

    class Vault:
        def read(self):
            return {"contact": "unit@example.org", "access": "fake"}

    calls = []

    def route(req):
        calls.append((req.method, req.url.path))
        data = {"id": "412", "name": "Dev", "employer": {"id": "10", "name": "Test"}}
        if req.url.path == "/me":
            return httpx.Response(200, json={"is_applicant": True})
        if req.url.path == "/vacancies":
            return httpx.Response(
                200, json={"pages": 1, "items": [data, data, {**data, "id": "413", "name": "Skip"}]}
            )
        assert req.url.path == "/vacancies/412"
        return httpx.Response(200, json={**data, "description": "QA"})

    def factory(vault, db, control, interval):
        return HHClient(vault, db, control, httpx.MockTransport(route), 0)

    db = Store(tmp_path / "db")
    db.save(db.settings().model_copy(update={"mode": TEST, "source": LIVE}))
    p = Profile(name="p", titles=["Dev"])
    db.save(p)
    Pipeline(db, Vault(), Control(), hh_factory=factory, ai_factory=AI).run([p])
    assert calls == [("GET", "/me"), ("GET", "/vacancies"), ("GET", "/vacancies/412")]
    assert db.overview(LIVE)["queued"] == 1 and not db.jobs(DEMO)
    with pytest.raises(ValueError):
        db.authorize_handoff(next(j["id"] for j in db.jobs(LIVE) if j["queued"]), True)


def test_generation_timeout_degrades_to_manual(tmp_path):
    from hh_hunter.api.ollama_client import ModelUnavailable

    calls = []

    class SlowModel(AI):
        def assess(self, *args):
            calls.append("attempt")
            raise ModelUnavailable("Ollama · Превышено время")

    db = Store(tmp_path / "db")
    Pipeline(db, None, Control(), ai_factory=SlowModel).run([db.items(Profile)[0]])
    assert calls == ["attempt"]
    assert all(not j["queued"] and j["status"] == MANUAL for j in db.jobs(DEMO))
