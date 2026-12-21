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
