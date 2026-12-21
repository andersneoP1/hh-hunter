from concurrent.futures import ThreadPoolExecutor

import pytest

from hh_hunter.database import Store
from hh_hunter.models import LIVE, PENDING, PREPARED, SEMI, SENT, UNKNOWN, Profile, Vacancy


def test_migration_restart_and_backup(tmp_path):
    path = tmp_path / "local.db"
    db = Store(path)
    p = Profile(name="Пример", queries=["QA"])
    db.save(p)
    k = db.register(Vacancy(id="1", title="QA"), p, "", db.start(LIVE))
    db2 = Store(path)
    assert db2.find(Profile, p.id) == p
    assert db2.job(k)["status"] == PENDING
    assert db2.sessions(LIVE)[0]["summary"] == "Прервано"
    assert Store(db2.backup(tmp_path)).find(Profile, p.id) == p
    with db.connect() as con:
        con.execute("PRAGMA user_version=40")
    with pytest.raises(ValueError):
        Store(path)


def test_queue_guard(tmp_path):
    db = Store(tmp_path / "local.db")
    p = db.items(Profile)[0]
    session = db.start(LIVE)
    v = Vacancy(id="1", title="Test", employer="10")
    k = db.register(v, p, "cv", session)
    db.update(k, PREPARED, queued=True)
    assert db.register(v, p, "cv", session) is None
    with pytest.raises(ValueError):
        db.authorize_handoff(k, True)
    db.save(db.settings().model_copy(update={"mode": SEMI, "source": LIVE}))
    db.authorize_handoff(k, True)
    assert db.job(k)["status"] == UNKNOWN
    with pytest.raises(ValueError):
        db.authorize_handoff(k, True)
    assert db.register(v, p, "other", session, True) is None
    db.confirm("1", SENT)
    assert db.job(k)["status"] == SENT
    k2 = db.register(v.model_copy(update={"id": "2"}), p, "cv", session)
    db.update(k2, PREPARED, queued=True)
    with pytest.raises(ValueError, match="по компании"):
        db.authorize_handoff(k2)


def test_concurrent(tmp_path):
    db = Store(tmp_path / "db")
    p = db.items(Profile)[0]
    v = Vacancy(id="23", title="x")
    with ThreadPoolExecutor(4) as pool:
        ids = list(pool.map(lambda _: db.register(v, p, "", "s"), range(10)))
    assert sum(bool(x) for x in ids) == 1
    db.block(LIVE, "Вакансия", "23")
    assert db.jobs(LIVE)[0]["reason"] == "Чёрный список"


def test_upgrade_existing_database(tmp_path):
    import sqlite3

    from hh_hunter.database import SCHEMA, VERSION

    path = tmp_path / "v1.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    p = Profile(name="Существующий")
    conn.execute("INSERT INTO library VALUES(?,?,?)", ("Profile", p.id, p.model_dump_json()))
    conn.commit()
    conn.close()
    db = Store(path)
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == VERSION
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.items(Profile) == [p]


@pytest.mark.parametrize(
    ("field", "message"),
    [("daily_limit", "за день"), ("run_limit", "за запуск"), ("profile_limit", "по профилю")],
)
def test_limits(tmp_path, field, message):
    db = Store(tmp_path / "db")
    p = db.items(Profile)[0]
    limits = {field: 1}
    if field == "profile_limit":
        p = p.model_copy(update=limits)
        db.save(p)
        limits = {}
    db.save(db.settings().model_copy(update={"mode": SEMI, "source": LIVE, **limits}))
    for i in ("1", "2"):
        k = db.register(Vacancy(id=i, title="Test", employer=i), p, "", "session")
        db.update(k, PREPARED, queued=True)
        if i == "1":
            db.authorize_handoff(k, True)
        else:
            with pytest.raises(ValueError, match=message):
                db.authorize_handoff(k)
