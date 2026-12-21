import base64
import hashlib
import html
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from pydantic import ValidationError

from .. import __version__
from ..models import Profile, Resume, Vacancy
from .transport import Access, Problem, Transport

CALLBACK = "http://127.0.0.1:48627/callback"


def plain(text):
    text = re.sub(r"</?(?:p|li|br|div)\b[^>]*>", "\n", text or "", flags=re.I)
    return html.unescape(re.sub(r"<[^>]*>", "", text)).strip()


def names(values):
    if not isinstance(values, list):
        values = [values]
    return [x["name"] for x in values if isinstance(x, dict) and x.get("name")]


def vacancy(data):
    try:
        employer = data.get("employer") or {}
        region = data.get("area") or {}
        pay = data.get("salary_range") or data.get("salary") or {}
        snippet = data.get("snippet") or {}
        return Vacancy(
            id=str(data["id"]),
            title=data["name"],
            company=employer.get("name", ""),
            employer=str(employer.get("id") or ""),
            agency=employer.get("type") == "agency",
            city=region.get("name", ""),
            area=str(region.get("id", "")),
            low=pay.get("from"),
            high=pay.get("to"),
            gross=pay.get("gross"),
            pay_period=(pay.get("mode") or {}).get("id", "MONTH"),
            currency=pay.get("currency") or "",
            formats=names(data.get("work_format")),
            experience=(data.get("experience") or {}).get("name", ""),
            employment=names(data.get("employment_form")) + names(data.get("employment")),
            schedules=names(data.get("work_schedule_by_days")) + names(data.get("schedule")),
            published=data.get("published_at"),
            archived=bool(data.get("archived") or data.get("closed_for_applicants")),
            test=bool(data.get("has_test")),
            applied=bool(
                set(data.get("relations") or [])
                & {"got_response", "got_invitation", "got_rejection", "blacklisted"}
            ),
            description=plain(data.get("description")),
            requirement=plain(snippet.get("requirement")),
            responsibility=plain(snippet.get("responsibility")),
            skills=names(data.get("key_skills")),
        )
    except (TypeError, KeyError, AttributeError, ValidationError):
        raise Problem("HH.ru · Некорректная карточка вакансии") from None


class OAuth:
    def __init__(self, client_id, redirect=CALLBACK):
        if not re.fullmatch(
            r"https://[A-Za-z0-9._/-]+|http://127\.0\.0\.1:\d{1,5}/[A-Za-z0-9/_-]+", redirect
        ):
            raise Access(
                "Укажите зарегистрированный HTTPS или локальный Redirect URI без параметров"
            )
        self.redirect = redirect
        self.state = secrets.token_urlsafe(32)
        self.verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(self.verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        self.url = "https://hh.ru/oauth/authorize?" + urlencode(
            dict(
                response_type="code",
                client_id=client_id,
                redirect_uri=redirect,
                state=self.state,
                code_challenge=challenge,
                code_challenge_method="S256",
            )
        )

    def code(self, location):
        params = parse_qs(urlsplit(location).query)
        if (
            not self.state
            or location.split("?")[0] != self.redirect
            or params.get("state") != [self.state]
            or not params.get("code")
        ):
            raise Access("Адрес возврата или state не совпадает. Повторите вход")
        self.state = ""
        return params["code"][0]


class HHClient(Transport):
    def __init__(self, vault, store=None, control=None, transport=None, interval=1):
        self.vault = vault
        self.auth = vault.read()
        contact = self.auth.get("contact", "")
        if not re.fullmatch(r"[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", contact):
            raise Access("В настройках HH.ru укажите контактный e-mail разработчика приложения")
        super().__init__("https://api.hh.ru", "HH.ru", 20, control, transport, interval, store)
        self.http.headers["HH-User-Agent"] = f"HHHunter/{__version__} ({contact})"

    def token(self, **params):
        response = self.request("POST", "/token", retry=False, data=params)
        if response.status_code in (400, 401, 403):
            raise Access(
                "HH.ru · Не удалось получить токен. Проверьте регистрацию приложения и войдите заново"
            )
        data = self.read(response)
        if (
            not isinstance(data, dict)
            or not data.get("access_token")
            or not data.get("refresh_token")
        ):
            raise Access("HH.ru · Не получен токен соискателя")
        self.auth.update(
            access=data["access_token"],
            refresh=data["refresh_token"],
            expires=time.time() + int(data.get("expires_in", 0)),
        )
        self.vault.write(self.auth)

    def exchange(self, oauth, location):
        self.token(
            grant_type="authorization_code",
            code=oauth.code(location),
            redirect_uri=oauth.redirect,
            code_verifier=oauth.verifier,
            client_id=self.auth["client_id"],
            client_secret=self.auth["secret"],
        )
        return self.me()

    def get(self, path, params=None):
        if not (
            (path.startswith("/") and not path.startswith("//"))
            or path.startswith("https://api.hh.ru/")
        ):
            raise Access("Отклонён адрес вне API HH.ru")
        if not self.auth.get("access"):
            raise Access("Подключите приложение через настройки HH.ru")
        for attempt in range(2):
            response = self.request(
                "GET",
                path,
                params=params,
                headers={"Authorization": "Bearer " + self.auth["access"]},
            )
            if response.status_code in (401, 403):
                try:
                    errors = response.json().get("errors", [])
                    codes = {x.get("value") for x in errors if x.get("type") == "oauth"}
                except (ValueError, AttributeError, TypeError):
                    codes = set()
                if (
                    not attempt
                    and self.auth.get("refresh")
                    and (
                        "token_expired" in codes
                        or (
                            self.auth.get("expires", 0)
                            and time.time() >= self.auth["expires"]
                            and codes
                        )
                    )
                ):
                    self.token(grant_type="refresh_token", refresh_token=self.auth["refresh"])
                    continue
            return self.read(response)
        raise Access("Войдите в HH.ru повторно")

    def check_search(self):
        me = self.get("/me")
        if not me.get("is_applicant") and not me.get("is_application"):
            raise Access("Ожидается токен приложения или соискателя")
        return me

    def me(self):
        me = self.get("/me")
        if not me.get("is_applicant"):
            raise Access("Ожидается учётная запись соискателя")
        return me

    def linked(self, field):
        link = self.me().get(field)
        if not link or not link.startswith("https://api.hh.ru/"):
            raise Access("HH.ru не предоставил доступ к этому разделу")
        result = []
        for page in range(20):
            data = self.get(link, {"page": page, "per_page": 50})
            result.extend(data["items"])
            if page + 1 >= data.get("pages", 1):
                break
        return result

    def resumes(self):
        result = []
        for row in self.linked("resumes_url"):
            rid = str(row["id"])
            if not re.fullmatch("[a-zA-Z0-9_-]{1,90}", rid):
                continue
            r = self.get("/resumes/" + rid)
            title = r.get("title") or "Без названия"
            exp = "\n".join(
                " · ".join(
                    filter(
                        None,
                        [
                            e.get("position"),
                            e.get("company"),
                            e.get("start"),
                            e.get("end"),
                            e.get("description"),
                        ],
                    )
                )
                for e in r.get("experience") or []
            )
            result.append(
                Resume(
                    id="hh_" + rid,
                    remote_id=rid,
                    name=title,
                    role=title,
                    text=r.get("skills") or title,
                    skills=", ".join(r.get("skill_set") or []),
                    experience=exp,
                    status=(r.get("status") or {}).get("name", "HH.ru"),
                )
            )
        return result

    def history(self):
        return [
            (str(item["vacancy"]["id"]), (item.get("state") or {}).get("id", ""))
            for item in self.linked("negotiations_url")
            if item.get("vacancy")
        ]

    def search(self, p: Profile):
        seen = set()
        for query in p.queries or [""]:
            params = {
                "per_page": p.per_page,
                "order_by": {
                    "По свежести": "publication_time",
                    "По зарплате": "salary_desc",
                    "По соответствию": "relevance",
                }[p.sort],
            }
            if query:
                params["text"] = query
            if p.days:
                params["period"] = p.days
            if p.areas:
                params["area"] = p.areas
            if not p.allow_missing:
                params["only_with_salary"] = "true"
            for page in range(p.pages):
                data = self.get("/vacancies", {**params, "page": page})
                for item in data["items"]:
                    v = vacancy(item)
                    if v.id not in seen:
                        seen.add(v.id)
                        yield v
                if page + 1 >= data["pages"]:
                    break

    def details(self, v):
        if not v.id.isdecimal():
            raise Problem("Неверный код вакансии")
        full = vacancy(self.get("/vacancies/" + v.id))
        if v.id != full.id:
            raise Problem("Идентификаторы вакансий различаются")
        return full.model_copy(
            update={"requirement": v.requirement, "responsibility": v.responsibility}
        )

    def dictionaries(self):
        tree = self.get("/areas")
        areas = {}

        def add(branch, path=""):
            for node in branch:
                label = path + node["name"]
                areas[str(node["id"])] = label
                add(node.get("areas", []), label + " / ")

        add(tree)
        data = self.get("/dictionaries")
        mapping = {
            "formats": ["work_format"],
            "employment": ["employment_form", "employment"],
            "experiences": ["experience"],
            "schedules": ["work_schedule_by_days", "schedule"],
        }
        return {
            "areas": areas,
            **{key: [n for k in keys for n in names(data.get(k))] for key, keys in mapping.items()},
        }
