import time
from email.utils import parsedate_to_datetime
from threading import Event

import httpx


class Problem(Exception):
    """Only safe, localised messages. Never echo headers, URLs or response bodies."""


class Stopped(Exception):
    pass


class Access(Problem):
    pass


class Missing(Problem):
    pass


class RateLimit(Access):
    pass


class Control:
    def __init__(self):
        self.stopped = Event()
        self.paused = Event()

    def check(self):
        while self.paused.is_set() and not self.stopped.wait(0.15):
            pass
        if self.stopped.is_set():
            raise Stopped

    def wait(self, seconds):
        self.stopped.wait(seconds)
        self.check()


def delay(value, default):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError, AttributeError):
            return default


class Transport:
    def __init__(self, url, name, timeout, control=None, transport=None, interval=0, store=None):
        self.control = control or Control()
        self.name = name
        self.interval = interval
        self.store = store
        self.next_time = 0
        self.http = httpx.Client(
            base_url=url,
            timeout=httpx.Timeout(timeout, connect=5),
            trust_env=False,
            transport=transport,
        )

    def close(self):
        self.http.close()

    def request(self, method, path, *, retry=True, **kwargs):
        for attempt in range(2 if retry else 1):
            self.control.check()
            until = self.store.get("retry_after", 0) if self.store else 0
            remaining = max(until, self.next_time) - time.time()
            if remaining > 60:
                raise RateLimit(f"{self.name} ограничил запросы. Подождите {int(remaining) + 1} с.")
            if remaining > 0:
                self.control.wait(remaining)
            self.next_time = time.time() + self.interval
            try:
                response = self.http.request(method, path, **kwargs)
            except httpx.HTTPError as e:
                if not attempt and retry:
                    self.control.wait(0.6)
                    continue
                message = (
                    "Время ожидания истекло"
                    if isinstance(e, httpx.TimeoutException)
                    else "Нет подключения. Проверьте адрес и сеть"
                )
                raise Problem(f"{self.name} · {message}") from None
            self.control.check()
            if response.status_code in (429, 500, 502, 503, 504):
                seconds = delay(
                    response.headers.get("Retry-After"), 10 if response.status_code == 429 else 1
                )
                self.next_time = max(self.next_time, time.time() + seconds)
                if self.store and (
                    response.status_code == 429 or "Retry-After" in response.headers
                ):
                    self.store.put("retry_after", self.next_time)
                if retry and not attempt and seconds <= 60:
                    continue
                if response.status_code == 429 or seconds > 60:
                    raise RateLimit(
                        f"{self.name} ограничил запросы. Подождите {int(seconds) + 1} с."
                    )
            return response
        raise Problem("Запрос завершился ошибкой")

    def read(self, response):
        if response.status_code == 404:
            raise Missing(f"{self.name} · Данные или модель недоступны (404)")
        if response.status_code in (401, 403):
            raise Access(
                f"{self.name} · Нет доступа. Проверьте разрешения, авторизацию или CAPTCHA на сайте"
            )
        if not response.is_success:
            raise Problem(f"{self.name} · Ошибка HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise Problem(f"{self.name} · Некорректный ответ сервера") from None
