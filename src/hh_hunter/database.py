"""Small SQLite repository. Each operation owns its connection and transaction."""

import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .models import (
    FINAL,
    LIVE,
    LOCAL,
    MANUAL,
    PENDING,
    PREPARED,
    SEMI,
    SENT,
    UNKNOWN,
    Assessment,
    Named,
    Profile,
    Prompt,
    Settings,
    Template,
    Vacancy,
    uid,
)

SCHEMA = """
CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE library(kind TEXT NOT NULL,id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE INDEX library_kind ON library(kind);
CREATE TABLE blocked_items(source TEXT,kind TEXT,value TEXT,PRIMARY KEY(source,kind,value));
CREATE TABLE execution_sessions(id TEXT PRIMARY KEY,source TEXT,start REAL,finish REAL,summary TEXT);
CREATE TABLE events(id INTEGER PRIMARY KEY,created REAL,level TEXT,message TEXT);
CREATE TABLE vacancies(id TEXT PRIMARY KEY,source TEXT,employer TEXT,data TEXT NOT NULL,viewed INTEGER DEFAULT 0);
CREATE TABLE ai_assessments(key TEXT PRIMARY KEY, data TEXT NOT NULL, created REAL);
CREATE TABLE jobs(id INTEGER PRIMARY KEY,vacancy TEXT NOT NULL REFERENCES vacancies(id),
 profile TEXT NOT NULL,profile_name TEXT NOT NULL,resume TEXT NOT NULL,session TEXT NOT NULL,
 created REAL,updated REAL,status TEXT NOT NULL,reason TEXT NOT NULL,queued INTEGER DEFAULT 0,
 assessment TEXT,seconds REAL,letter TEXT DEFAULT '', UNIQUE(vacancy,profile,resume));
CREATE INDEX by_created ON jobs(created,profile);
CREATE INDEX by_queue ON jobs(queued,updated);
CREATE TABLE applications(vacancy TEXT PRIMARY KEY,resume TEXT,employer TEXT,profile TEXT,
 session TEXT,created REAL,status TEXT,UNIQUE(vacancy,resume));
CREATE INDEX employer_history ON applications(employer,created);
CREATE TABLE application_events(id INTEGER PRIMARY KEY,job INTEGER,status TEXT,created REAL);
PRAGMA user_version=1;
"""
VERSION = 2


def revision(s, p, r, prompt, template):
    """Identify a screening configuration without storing another resume copy."""
    data = [
        s.model_dump(
            include={"model", "temperature", "context", "output", "description", "reasoning"}
        ),
        p.model_dump(
            exclude={"name", "priority", "pages", "per_page", "enabled", "processed", "seen"}
        ),
        r.facts() if r else None,
        prompt.text if prompt else None,
        template.model_dump() if template else None,
    ]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


SELECT = """SELECT j.*,v.source,v.data,v.viewed,v.employer,a.status AS reply FROM jobs j
 JOIN vacancies v ON v.id=j.vacancy LEFT JOIN applications a ON a.vacancy=j.vacancy"""
ACTIVE = ("Проверяется", "Анализируется", "Подготовка письма")


def unpack(row):
    d = dict(row)
    d["v"] = Vacancy.model_validate_json(d.pop("data"))
    if d["assessment"]:
        d["assessment"] = Assessment.model_validate_json(d["assessment"])
    if d["reply"]:
        d["status"] = d["reply"]
        d["queued"] = 0
    return d


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > VERSION:
                raise ValueError("База создана более новой версией приложения")
            if version < 1:
                db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
                initial = [
                    Profile(name="Первый поиск"),
                    Profile(
                        name="Демо · Аналитика",
                        enabled=False,
                        queries=["аналитик"],
                        mandatory=["SQL"],
                    ),
                    Profile(
                        name="Демо · Разработка",
                        enabled=False,
                        queries=["разработчик"],
                        formats=["Из дома"],
                    ),
                    Prompt(name="Основная инструкция"),
                    Template(name="Короткое письмо"),
                ]
                for item in initial:
                    db.execute(
                        "INSERT INTO library VALUES(?,?,?)",
                        (type(item).__name__, item.id, item.model_dump_json()),
                    )
                self._put(db, "settings", Settings(active=initial[0].id).model_dump_json())
            if version < 2:
                db.execute("ALTER TABLE jobs ADD COLUMN revision TEXT NOT NULL DEFAULT ''")
                db.execute(
                    "CREATE UNIQUE INDEX one_queued_per_vacancy ON jobs(vacancy) WHERE queued=1"
                )
                db.execute("PRAGMA user_version=2")
            db.execute(
                "UPDATE execution_sessions SET finish=?,summary='Прервано' WHERE finish IS NULL",
                (time.time(),),
            )
            db.execute(
                "UPDATE jobs SET status=?,reason='Прервано. Повторите анализ',queued=0 WHERE status IN (?,?,?)",
                (PENDING, *ACTIVE),
            )

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=8)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def backup(self, directory):
        dest = directory / f"HHHunter-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite"
        with self.connect() as db:
            out = sqlite3.connect(dest)
            try:
                db.backup(out)
            finally:
                out.close()
        return dest

    def _put(self, db, key, value):
        db.execute("INSERT OR REPLACE INTO app_settings VALUES(?,?)", (key, value))

    def put(self, key, value):
        with self.connect(True) as db:
            self._put(db, key, json.dumps(value, ensure_ascii=False))

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def settings(self):
        return Settings.model_validate(self.get("settings", {}))

    def save(self, item: Named | Settings):
        item = type(item).model_validate(item.model_dump())
        if isinstance(item, Settings):
            self.put("settings", item.model_dump())
            return
        with self.connect(True) as db:
            db.execute(
                "INSERT INTO library VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data WHERE kind=excluded.kind",
                (type(item).__name__, item.id, item.model_dump_json()),
            )

    def items(self, model):
        with self.connect() as db:
            return [
                model.model_validate_json(row[0])
                for row in db.execute(
                    "SELECT data FROM library WHERE kind=? ORDER BY rowid", (model.__name__,)
                )
            ]

    def find(self, model, item_id="", fallback=False):
        items = self.items(model)
        return next(
            (i for i in items if i.id == item_id),
            items[0] if fallback and not item_id and items else None,
        )

    def remove(self, item):
        with self.connect(True) as db:
            db.execute("DELETE FROM library WHERE id=?", (item.id,))

    def block(self, source, kind, value):
        with self.connect(True) as db:
            db.execute("INSERT OR IGNORE INTO blocked_items VALUES (?,?,?)", (source, kind, value))
            column = "id" if kind == "Вакансия" else "employer"
            db.execute(
                f"""UPDATE jobs SET queued=0,status='Пропущено',reason='Чёрный список'
            WHERE vacancy IN (SELECT id FROM vacancies WHERE source=? AND {column}=?) AND vacancy NOT IN (SELECT vacancy FROM applications)""",
                (source, value),
            )

    def blocked(self, source):
        with self.connect() as db:
            return {
                (r[0], r[1])
                for r in db.execute(
                    "SELECT kind,value FROM blocked_items WHERE source=?", (source,)
                )
            }

    def unblock(self, source, kind, value):
        with self.connect(True) as db:
            db.execute(
                "DELETE FROM blocked_items WHERE source=? AND kind=? AND value=?",
                (source, kind, value),
            )

    def start(self, source):
        session = uid()
        with self.connect(True) as db:
            db.execute(
                "INSERT INTO execution_sessions VALUES(?,?,?,NULL,NULL)",
                (session, source, time.time()),
            )
        return session

    def finish(self, session, summary):
        with self.connect(True) as db:
            db.execute(
                "UPDATE execution_sessions SET finish=?,summary=? WHERE id=?",
                (time.time(), summary, session),
            )
            db.execute(
                "UPDATE jobs SET status=?,reason='Прервано',queued=0 WHERE session=? AND status in (?,?,?)",
                (PENDING, session, *ACTIVE),
            )

    def sessions(self, source):
        with self.connect() as db:
            return list(
                db.execute(
                    "SELECT * FROM execution_sessions WHERE source=? ORDER BY start DESC LIMIT 200",
                    (source,),
                )
            )

    def log(self, level, message):
        with self.connect(True) as db:
            db.execute(
                "INSERT INTO events(created,level,message) VALUES (?,?,?)",
                (time.time(), level, message),
            )
            db.execute("DELETE FROM events WHERE id<=last_insert_rowid()-3000")

    def events(self):
        with self.connect() as db:
            return list(db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 3000"))

    def cached(self, key):
        with self.connect() as db:
            r = db.execute("SELECT data FROM ai_assessments WHERE key=?", (key,)).fetchone()
            return Assessment.model_validate_json(r[0]) if r else None

    def cache(self, key, result):
        with self.connect(True) as db:
            db.execute(
                "INSERT OR REPLACE INTO ai_assessments VALUES(?,?,?)",
                (key, result.model_dump_json(), time.time()),
            )

    def local_vacancies(self):
        with self.connect() as db:
            return [
                Vacancy.model_validate_json(r[0])
                for r in db.execute("SELECT data FROM vacancies WHERE source=?", (LOCAL,))
            ]

    def jobs(self, source, since=0, profile=""):
        with self.connect() as db:
            return [
                unpack(r)
                for r in db.execute(
                    SELECT
                    + " WHERE v.source=? AND j.created>=? AND (?='' OR j.profile=?) ORDER BY j.updated DESC",
                    (source, since, profile, profile),
                )
            ]

    def job(self, key):
        with self.connect() as db:
            row = db.execute(SELECT + " WHERE j.id=?", (key,)).fetchone()
            return unpack(row) if row else None

    def viewed(self, key):
        with self.connect(True) as db:
            db.execute(
                "UPDATE vacancies SET viewed=1 WHERE id=(SELECT vacancy FROM jobs WHERE id=?)",
                (key,),
            )

    def register(
        self, v: Vacancy, p: Profile, resume: str, session: str, force=False, fingerprint=""
    ):
        with self.connect(True) as db:
            if db.execute("SELECT 1 FROM applications WHERE vacancy=?", (v.id,)).fetchone():
                return None
            if (
                p.seen
                and not force
                and db.execute(
                    "SELECT 1 FROM vacancies WHERE id=? AND viewed=1", (v.id,)
                ).fetchone()
            ):
                return None
            old = db.execute(
                "SELECT id,status,queued,revision FROM jobs WHERE vacancy=? AND profile=? AND resume=?",
                (v.id, p.id, resume),
            ).fetchone()
            if (
                old
                and old["revision"] == fingerprint
                and not force
                and (
                    old["queued"]
                    or (p.processed and old["status"] not in (MANUAL, PENDING, "Ошибка"))
                )
            ):
                return None
            db.execute(
                "INSERT OR IGNORE INTO vacancies(id,source,employer,data) VALUES(?,?,?,?)",
                (v.id, v.source, v.employer_key, v.model_dump_json()),
            )
            now = time.time()
            row = db.execute(
                """INSERT INTO jobs(vacancy,profile,profile_name,resume,session,created,updated,status,reason)
            VALUES(?,?,?,?,?,?,?,?,'') ON CONFLICT(vacancy,profile,resume) DO UPDATE SET
            profile_name=excluded.profile_name,session=excluded.session,updated=excluded.updated,
            status=excluded.status,reason='',queued=0,assessment=NULL,seconds=NULL RETURNING id""",
                (v.id, p.id, p.name, resume, session, now, now, ACTIVE[0]),
            ).fetchone()
            db.execute("UPDATE jobs SET revision=? WHERE id=?", (fingerprint, row[0]))
            db.execute(
                "UPDATE jobs SET queued=0,status=?,reason='Резюме изменилось' WHERE vacancy=? AND profile=? AND queued=1 AND resume!=?",
                (PENDING, v.id, p.id, resume),
            )
            return row[0]

    def update(self, key, status, reason="", **changes):
        if not changes.keys() <= {"letter", "assessment", "seconds", "queued"} or status in FINAL:
            raise ValueError("Недопустимый переход")
        if changes.get("assessment"):
            changes["assessment"] = changes["assessment"].model_dump_json()
        changes.update(status=status, reason=reason, updated=time.time())
        setters = ",".join(f"{name}=?" for name in changes)
        with self.connect(True) as db:
            if changes.get("queued"):
                row = db.execute(SELECT + " WHERE j.id=?", (key,)).fetchone()
                if (
                    not row
                    or row["reply"]
                    or db.execute(
                        """SELECT 1 FROM jobs WHERE vacancy=? AND queued=1 AND id!=?""",
                        (row["vacancy"], key),
                    ).fetchone()
                ):
                    raise ValueError("По вакансии уже есть отклик или запись в очереди")
            db.execute(
                f"UPDATE jobs SET {setters} WHERE id=? AND vacancy NOT IN (SELECT vacancy FROM applications)",
                (*changes.values(), key),
            )
            db.execute(
                "INSERT INTO application_events(job,status,created) VALUES(?,?,?)",
                (key, status, time.time()),
            )

    def overview(self, source):
        with self.connect() as db:
            return dict(
                db.execute(
                    """SELECT count(DISTINCT j.vacancy) AS total,
             count(j.assessment) AS assessments,
             count(CASE WHEN j.status='Отклик подготовлен' OR a.status IS NOT NULL THEN 1 END) AS fits,
             count(CASE WHEN j.status='Отклик подготовлен' THEN 1 END) AS prepared,
             count(CASE WHEN j.status IN ('Пропущено','Не подходит') THEN 1 END) AS skipped,
             count(CASE WHEN j.status='Ошибка' OR (j.status='Требует проверки' AND j.reason LIKE 'Ollama%') THEN 1 END) AS errors,
             count(DISTINCT CASE WHEN a.status!='Результат неизвестен' THEN j.vacancy END) AS sent,
             count(CASE WHEN j.queued=1 THEN 1 END) AS queued
             FROM jobs j JOIN vacancies v ON v.id=j.vacancy
             LEFT JOIN applications a ON a.vacancy=j.vacancy WHERE v.source=?""",
                    (source,),
                ).fetchone()
            )

    def details(self, v):
        with self.connect(True) as db:
            if v.archived:
                db.execute("DELETE FROM jobs WHERE vacancy=?", (v.id,))
                db.execute("DELETE FROM vacancies WHERE id=?", (v.id,))
            else:
                db.execute(
                    "UPDATE vacancies SET data=?,employer=? WHERE id=?",
                    (v.model_dump_json(), v.employer_key, v.id),
                )

    def check_limits(self, db, row, p, s):
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        checks = [
            ("session=?", row["session"], 0, s.run_limit, "за запуск"),
            ("1=?", 1, midnight, s.daily_limit, "за день"),
            ("profile=?", p.id, midnight, p.profile_limit, "по профилю за день"),
            (
                "employer=?",
                row["employer"],
                time.time() - p.employer_days * 86400,
                p.employer_limit,
                "по компании",
            ),
        ]
        for cond, val, since, limit, label in checks:
            if (
                limit
                and db.execute(
                    f"SELECT count(*) FROM applications WHERE {cond} AND created>=?", (val, since)
                ).fetchone()[0]
                >= limit
            ):
                raise ValueError(f"Достигнут лимит {label}")

    def authorize_handoff(self, key, reserve=False):
        """Reserve before opening a browser. No POST, no assumed delivery."""
        s = self.settings()
        with self.connect(True) as db:
            row = db.execute(SELECT + " WHERE j.id=?", (key,)).fetchone()
            if s.mode != SEMI or s.source != LIVE or not row or row["source"] != LIVE:
                raise ValueError("Доступно только для HH.ru в полуавтоматическом режиме")
            if row["reply"] or not row["queued"] or row["status"] != PREPARED:
                raise ValueError("Нет готового отклика или он уже учтён")
            p = self.find(Profile, row["profile"])
            if not p or not p.enabled:
                raise ValueError("Профиль недоступен")
            self.check_limits(db, row, p, s)
            if reserve:
                db.execute(
                    "INSERT INTO applications VALUES(?,?,?,?,?,?,?)",
                    (
                        row["vacancy"],
                        row["resume"],
                        row["employer"],
                        p.id,
                        row["session"],
                        time.time(),
                        UNKNOWN,
                    ),
                )
                db.execute("UPDATE jobs SET queued=0 WHERE vacancy=?", (row["vacancy"],))

    def confirm(self, vacancy, status):
        if status not in (SENT, "Отказ", "Приглашение", None):
            raise ValueError("Неизвестный результат")
        with self.connect(True) as db:
            if status is None:
                db.execute(
                    "DELETE FROM applications WHERE vacancy=? AND status=?", (vacancy, UNKNOWN)
                )
            else:
                db.execute("UPDATE applications SET status=? WHERE vacancy=?", (status, vacancy))

    def sync_reply(self, vacancy, status):
        with self.connect(True) as db:
            row = db.execute(SELECT + " WHERE j.vacancy=? LIMIT 1", (vacancy,)).fetchone()
            if not row or row["source"] != LIVE:
                return
            db.execute(
                """INSERT INTO applications VALUES(?,?,?,?,?,?,?)
             ON CONFLICT(vacancy) DO UPDATE SET status=excluded.status""",
                (
                    vacancy,
                    row["resume"],
                    row["employer"],
                    row["profile"],
                    row["session"],
                    time.time(),
                    status,
                ),
            )
            db.execute("UPDATE jobs SET queued=0 WHERE vacancy=?", (vacancy,))
