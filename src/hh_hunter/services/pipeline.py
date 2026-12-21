"""Background search. Only reads from HH and builds a local queue."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from threading import Lock

from ..api.hh_client import HHClient
from ..api.ollama_client import ModelUnavailable, OllamaClient
from ..api.transport import Access, Control, Missing, Problem
from ..database import ACTIVE, Store, revision
from ..demo import samples
from ..models import (
    ERROR,
    LIVE,
    LOCAL,
    MANUAL,
    PREPARED,
    REJECT,
    SKIP,
    Prompt,
    Resume,
    Template,
)
from .documents import prepare_letter
from .filters import reject, verdict


@dataclass
class Progress:
    stage: str
    done: int = 0
    total: int = 0
    info: str = ""


def on_schedule(s):
    hour = datetime.now().hour
    if s.start_hour <= s.end_hour:
        return s.start_hour <= hour < s.end_hour
    return hour >= s.start_hour or hour < s.end_hour


class TooManyErrors(Problem):
    pass


class Pipeline:
    def __init__(
        self,
        store: Store,
        vault,
        control: Control,
        notify=lambda progress: None,
        hh_factory=HHClient,
        ai_factory=OllamaClient,
    ):
        self.db = store
        self.vault = vault
        self.control = control
        self.notify = notify
        self.hh_factory = hh_factory
        self.ai_factory = ai_factory
        self.s = store.settings()
        self.lock = Lock()
        self.total = self.done = self.streak = self.errors = self.prepared = self.skipped = 0
        self.ai_error = None
        self.ai = self.hh = None

    def report(self, stage, info=""):
        self.notify(Progress(stage, self.done, self.total, info))

    def result(self, key, status, reason="", **fields):
        self.control.check()
        with self.lock:
            self.db.update(key, status, reason, **fields)
            self.done += 1
            if status == PREPARED:
                self.prepared += 1
            if status in (REJECT, SKIP):
                self.skipped += 1
            if status == ERROR or (status == MANUAL and reason.startswith(("Ollama", "HH.ru"))):
                self.errors += 1
                self.streak += 1
            else:
                self.streak = 0
            self.report(status, reason)
            if self.streak >= self.s.max_errors:
                raise TooManyErrors("Достигнут предел последовательных ошибок")

    def model(self, stack):
        if self.ai is None and not self.ai_error:
            try:
                self.report("Проверка Ollama")
                self.ai = self.ai_factory(self.s, self.control)
                stack.callback(self.ai.close)
                self.ai.ensure()
            except Problem as e:
                if not self.s.fallback:
                    raise
                self.ai_error = str(e)
                self.ai = None
                self.report("Только строгие фильтры", str(e))

    def analyze(self, key, v, p, r, prompt, t, force):
        self.control.check()
        fields = {}
        ai = self.ai
        try:
            if p.use_ai or p.exclusions or any(x.field == "Балл ИИ" for x in p.rules):
                if not ai:
                    self.result(
                        key, MANUAL, "Нет оценки ИИ. " + (self.ai_error or "Включите анализ")
                    )
                    return
                self.report("Анализ ИИ", v.title)
                self.db.update(key, ACTIVE[1])
                a, seconds = ai.assess(v, p, r, prompt, self.db, force)
                fields = dict(assessment=a, seconds=seconds)
                if reason := verdict(p, v, a):
                    self.result(key, REJECT, reason, **fields)
                    return
            else:
                self.result(key, MANUAL, "Фильтры пройдены. Подтвердите вручную")
                return
            self.control.check()
            self.db.update(key, ACTIVE[2], **fields)
            letter = prepare_letter(t, v, r, ai)
            self.result(key, PREPARED, letter=letter, queued=True, **fields)
        except ModelUnavailable as e:
            self.result(key, MANUAL, str(e), **fields)
            if not self.s.fallback:
                raise
            self.ai_error = str(e)
            self.ai = None
            self.report("Только строгие фильтры", str(e))
        except TooManyErrors:
            raise
        except Problem as e:
            self.result(key, MANUAL, str(e), **fields)
        except ValueError:
            self.result(key, SKIP, "Вакансия уже в очереди другого профиля", **fields)

    def filter_one(self, v, p, r, prompt, t, session, force, fingerprint):
        self.control.check()
        key = self.db.register(v, p, r.id if r else "", session, force, fingerprint)
        if not key:
            self.done += 1
            self.skipped += 1
            self.report("Уже обработано", v.title)
            return
        self.report("Проверка условий", v.title)
        if ("Вакансия", v.id) in self.blocked or ("Компания", v.employer_key) in self.blocked:
            self.result(key, SKIP, "Чёрный список")
            return
        if reason := reject(p, v, short=True):
            if v.archived:
                self.db.details(v)
                self.done += 1
                self.skipped += 1
                return
            self.result(key, SKIP, reason)
            return
        if self.hh:
            try:
                self.report("Загрузка описания", v.title)
                v = self.hh.details(v)
                self.db.details(v)
                if v.archived:
                    self.done += 1
                    self.skipped += 1
                    return
            except Access:
                raise
            except Missing:
                self.db.details(v.model_copy(update={"archived": True}))
                self.done += 1
                self.skipped += 1
                return
            except Problem as e:
                self.result(key, ERROR, str(e))
                return
        if reason := reject(p, v):
            self.result(key, SKIP, reason)
            return
        if not self.ai and t.mode == "ИИ" and not self.ai_error:
            self.result(key, MANUAL, "Нужен локальный ИИ для письма")
            return
        return key, v, p, r, prompt, t, force

    def run(self, profiles, selection=None):
        profiles = sorted((p for p in profiles if p.enabled), key=lambda p: -p.priority)
        if not profiles:
            raise Problem("Включите хотя бы один профиль поиска")
        if not on_schedule(self.s):
            raise Problem("Поиск вне рабочего расписания. Измените часы в настройках")
        self.blocked = self.db.blocked(self.s.source)
        session = self.db.start(self.s.source)
        summary = "Остановлено"
        try:
            with ExitStack() as stack:
                if self.s.source == LIVE:
                    self.report("Проверка HH.ru")
                    self.hh = self.hh_factory(
                        self.vault, self.db, self.control, interval=self.s.interval
                    )
                    stack.callback(self.hh.close)
                    self.hh.check_search()
                tasks = []
                for p in profiles:
                    self.control.check()
                    rid = p.resume or self.s.default_resume
                    r = self.db.find(Resume, rid)
                    if rid and (not r or r.status.startswith("Недоступно")):
                        raise Problem("Выбранное резюме недоступно. Проверьте профиль")
                    prompt = self.db.find(Prompt, p.prompt, True)
                    template = self.db.find(Template, p.template, True)
                    if not prompt or not template:
                        raise Problem("Укажите доступную инструкцию и шаблон в профиле")
                    if (
                        p.use_ai
                        or p.exclusions
                        or template.mode == "ИИ"
                        or any(x.field == "Балл ИИ" for x in p.rules)
                    ):
                        self.model(stack)
                    self.report("Поиск вакансий", p.name)
                    if selection is not None:
                        jobs = [
                            j["v"]
                            for j in selection
                            if j["profile"] == p.id and j["source"] == self.s.source
                        ]
                    elif self.s.source == LOCAL:
                        jobs = self.db.local_vacancies()
                        if not jobs:
                            raise Problem(
                                "Добавьте вакансию через «Вставить текст» в разделе поиска"
                            )
                    else:
                        jobs = self.hh.search(p) if self.hh else samples(p)
                    fingerprint = revision(self.s, p, r, prompt, template)
                    for v in jobs:
                        self.control.check()
                        tasks.append(
                            (v, p, r, prompt, template, session, selection is not None, fingerprint)
                        )
                        self.total += 1
                self.execute(tasks)
                summary = f"Обработано {self.done} · В очередь {self.prepared} · Пропущено {self.skipped} · Ошибок {self.errors}"
                self.report("Готово", summary)
                return summary
        except Problem:
            summary = "Прервано из-за ошибки"
            raise
        finally:
            self.db.finish(session, summary)

    def execute(self, tasks):
        # HH requests remain serial even for concurrent inference.
        with ThreadPoolExecutor(max_workers=self.s.parallel) as pool:
            pending = set()
            for task in tasks:
                self.control.check()
                if not on_schedule(self.s):
                    raise Problem("Рабочее время завершилось")
                if args := self.filter_one(*task):
                    pending.add(pool.submit(self.analyze, *args))
                if len(pending) >= self.s.parallel:
                    ready, pending = wait(pending, return_when=FIRST_COMPLETED)
                    for future in ready:
                        future.result()
            for future in pending:
                future.result()
