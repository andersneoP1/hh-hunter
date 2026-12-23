"""HH website recipes verified against captured pages; no account data or examples."""

import json
import subprocess
from pathlib import Path

from .transport import Access


def operation(name, path, items, fields, *, params=None, pick=None):
    params = params or []
    return dict(
        name=name,
        description=f"HH Hunter: {name}",
        request={"method": "GET", "url": "https://hh.ru/" + path, "headers": {}},
        slots=[{"param": p["name"], "at": ["path:1"]} for p in params],
        volatile=[],
        trigger={"url": "https://hh.ru/" + path},
        match={"method": "GET", "host": "hh.ru", "path": "/" + path.replace("{resumeId}", "*")},
        response={
            "format": "html",
            "html": {"items": items, "fields": fields},
            **({"pick": pick} if pick else {}),
        },
        params=params,
        readOnly=True,
        minTier=1,
        learnedLoggedIn=True,
    )


OPERATIONS = [
    operation(
        "listResumes",
        "applicant/profile/me",
        '[data-qa="resume"]',
        {"title": '[data-qa="resume-title"]', "url": 'a[href*="/resume/"]@href'},
        pick=[r"resumeId=url~/resume/([a-zA-Z0-9]+)", "title"],
    ),
    operation(
        "getResume",
        "resume/{resumeId}",
        "body",
        {
            "title": '[data-qa="resume-block-title-position"]',
            "text": '[data-qa="main-content"]',
            "skills": 'all:[data-qa^="skill-tag-"]',
        },
        params=[
            {"name": "resumeId", "type": "string", "required": True, "pattern": "[a-zA-Z0-9]{1,90}"}
        ],
    ),
    operation(
        "getHistory",
        "applicant/negotiations",
        '[data-qa="negotiations-item"]',
        {
            "url": 'a[href*="/vacancy/"]@href',
            "state": '[data-qa^="negotiations-tag"]',
            "stateTag": '[data-qa^="negotiations-tag"]@data-qa',
        },
        pick=[r"vacancyId=url~/vacancy/(\d+)", "state", "stateTag"],
    ),
]

SEARCH_URL = "https://hh.ru/search/vacancy?text={text}&area={area}&page={page}&items_on_page={perPage}&order_by={orderBy}&search_period={period}"
SEARCH_PARAMS = [
    {"name": "text", "type": "string", "required": True},
    {"name": "area", "type": "string", "required": True, "pattern": "\\d+"},
    {"name": "page", "type": "number", "default": 0, "min": 0, "max": 99},
    {"name": "perPage", "type": "number", "default": 20, "min": 1, "max": 100},
    {
        "name": "orderBy",
        "type": "string",
        "default": "publication_time",
        "enum": ["relevance", "publication_time", "salary_desc", "salary_asc"],
    },
    {"name": "period", "type": "string", "default": "0", "enum": ["0", "1", "3", "7"]},
]
OPERATIONS.extend(
    [
        dict(
            name="searchVacancies",
            description="HH Hunter: structured website search with paging",
            request={
                "method": "GET",
                "url": SEARCH_URL,
                "headers": {
                    "accept": "application/json",
                    "x-requested-with": "XMLHttpRequest",
                    "x-is-spa": "true",
                },
            },
            slots=[
                {"param": p, "at": ["query:" + q]}
                for p, q in [
                    ("text", "text"),
                    ("area", "area"),
                    ("page", "page"),
                    ("perPage", "items_on_page"),
                    ("orderBy", "order_by"),
                    ("period", "search_period"),
                ]
            ],
            volatile=[],
            trigger={"url": SEARCH_URL},
            match={"method": "GET", "host": "hh.ru", "path": "/search/vacancy"},
            response={
                "format": "json",
                "extract": "vacancySearchResult.vacancies",
                "pick": [
                    "vacancyId",
                    "name",
                    "company",
                    "compensation",
                    "area",
                    "publicationTime",
                    "workExperience",
                    "workFormats",
                    "employmentForm",
                    "workScheduleByDays",
                    "userTestPresent",
                    "closedForApplicants",
                    "userLabels",
                ],
            },
            params=SEARCH_PARAMS,
            readOnly=True,
            minTier=1,
            learnedLoggedIn=False,
        ),
        dict(
            name="getVacancy",
            description="HH Hunter: structured vacancy website page",
            request={
                "method": "GET",
                "url": "https://hh.ru/vacancy/{vacancyId}",
                "headers": {
                    "accept": "application/json",
                    "x-requested-with": "XMLHttpRequest",
                    "x-is-spa": "true",
                },
            },
            slots=[{"param": "vacancyId", "at": ["path:1"]}],
            volatile=[],
            trigger={"url": "https://hh.ru/vacancy/{vacancyId}"},
            match={"method": "GET", "host": "hh.ru", "path": "/vacancy/*"},
            response={
                "format": "json",
                "pick": [
                    "vacancy=vacancyView.vacancyFull.vacancy",
                    "labels=userLabelsForVacancies",
                ],
            },
            params=[
                {"name": "vacancyId", "type": "string", "required": True, "pattern": "\\d{1,20}"}
            ],
            readOnly=True,
            minTier=1,
            learnedLoggedIn=False,
        ),
        dict(
            name="dictionaries",
            description="HH Hunter: current website search filter dictionaries",
            request={
                "method": "GET",
                "url": "https://hh.ru/search/vacancy?text=python&area=113",
                "headers": {
                    "accept": "application/json",
                    "x-requested-with": "XMLHttpRequest",
                    "x-is-spa": "true",
                },
            },
            slots=[],
            volatile=[],
            trigger={"url": "https://hh.ru/search/vacancy?text=python&area=113"},
            match={"method": "GET", "host": "hh.ru", "path": "/search/vacancy"},
            response={
                "format": "json",
                "pick": [
                    "areas=searchClusters.area.groups",
                    "formats=searchClusters.work_format.groups",
                    "experiences=searchClusters.experience.groups",
                    "employment=searchClusters.employment_form.groups",
                    "schedules=searchClusters.work_schedule_by_days.groups",
                ],
            },
            params=[],
            readOnly=True,
            minTier=1,
            learnedLoggedIn=False,
        ),
    ]
)

VACANCY_PARAM = {"name": "vacancyId", "type": "string", "required": True, "pattern": "\\d{1,20}"}
POPUP_URL = "https://hh.ru/applicant/vacancy_response/popup"
OPERATIONS.append(
    dict(
        name="responseStatus",
        description="HH Hunter: validate an application without sending it",
        request={
            "method": "GET",
            "url": POPUP_URL
            + "?vacancyId={vacancyId}&isTest=no&withoutTest=no&lux=true&alreadyApplied=false",
            "headers": {},
        },
        slots=[{"param": "vacancyId", "at": ["query:vacancyId"]}],
        volatile=[],
        trigger={"url": "https://hh.ru/vacancy/{vacancyId}"},
        match={"method": "GET", "host": "hh.ru", "path": "/applicant/vacancy_response/popup"},
        response={"format": "json"},
        params=[VACANCY_PARAM],
        readOnly=True,
        minTier=1,
        learnedLoggedIn=True,
    )
)

# Field names and constants came from an intercepted, aborted HH form submission.
BOUNDARY = "----HHHunterApiAnythingForm"
FIELDS = {
    "_xsrf": "",
    "vacancy_id": "",
    "resume_hash": "",
    "ignore_postponed": "true",
    "incomplete": "false",
    "mark_applicant_visible_in_vacancy_country": "false",
    "country_ids": "[]",
    "letter": "",
    "lux": "true",
    "withoutTest": "no",
    "hhtmFromLabel": "",
    "hhtmSourceLabel": "",
}
BODY = (
    "".join(
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        for k, v in FIELDS.items()
    )
    + f"--{BOUNDARY}--\r\n"
)
OPERATIONS.append(
    dict(
        name="sendResponse",
        description="HH Hunter: send one explicitly confirmed application",
        request={
            "method": "POST",
            "url": POPUP_URL,
            "body": BODY,
            "headers": {
                "content-type": f"multipart/form-data; boundary={BOUNDARY}",
                "origin": "https://hh.ru",
                "x-requested-with": "XMLHttpRequest",
                "x-xsrftoken": "",
                "accept": "application/json",
            },
        },
        slots=[
            {"param": param, "at": ["form:" + field]}
            for param, field in [
                ("vacancyId", "vacancy_id"),
                ("resumeId", "resume_hash"),
                ("letter", "letter"),
            ]
        ]
        + [
            {"ref": "cookie:_xsrf", "at": ["form:_xsrf"]},
            {"ref": "cookie:_xsrf", "at": ["header:x-xsrftoken"]},
        ],
        volatile=[],
        trigger={"url": "https://hh.ru/vacancy/{vacancyId}"},
        match={"method": "POST", "host": "hh.ru", "path": "/applicant/vacancy_response/popup"},
        response={"format": "json"},
        params=[
            VACANCY_PARAM,
            {
                "name": "resumeId",
                "type": "string",
                "required": True,
                "pattern": "[a-zA-Z0-9]{1,90}",
            },
            {"name": "letter", "type": "string", "required": True},
        ],
        readOnly=False,
        minTier=1,
        learnedLoggedIn=True,
    )
)

# HH requires the current frontend build for SPA reads; resolve it from its own page.
OPERATIONS.append(
    dict(
        name="buildInfo",
        description="HH Hunter: current frontend build identifier",
        request={"method": "GET", "url": "https://hh.ru/search/vacancy?area=113", "headers": {}},
        slots=[],
        volatile=[],
        trigger={"url": "https://hh.ru/search/vacancy?area=113"},
        match={"method": "GET", "host": "hh.ru", "path": "/search/vacancy"},
        response={
            "format": "embedded",
            "embedded": {"regex": r"window\.globalVars\s*=\s*(\{)"},
            "extract": "build",
        },
        params=[],
        readOnly=True,
        minTier=1,
        learnedLoggedIn=False,
    )
)
for op in OPERATIONS:
    if op["name"] in {"searchVacancies", "getVacancy", "dictionaries"}:
        op["request"]["headers"]["x-static-version"] = ""
        op["slots"].append({"param": "build", "at": ["header:x-static-version"]})
        op["params"].append(
            {
                "name": "build",
                "type": "string",
                "required": True,
                "pattern": r"[0-9]+(?:\.[0-9]+){2,4}",
            }
        )


INSTALL = """
import {pathToFileURL} from 'node:url';
const {loadSite, saveSite, parseSite} = await import(pathToFileURL(process.argv[1]).href);
let input = '';
for await (const chunk of process.stdin) input += chunk;
const ops = JSON.parse(input);
const site = loadSite('hh').site;
const names = new Set(ops.map(op => op.name));
const previous = site.operations.find(op => op.name === 'getVacancy').request.headers;
const headers = {accept: 'text/html,application/xhtml+xml', 'accept-language': 'ru-RU,ru;q=0.8'};
if (previous['user-agent']) headers['user-agent'] = previous['user-agent'];
for (const op of ops) op.request.headers = {...headers, ...op.request.headers};
site.operations = [...site.operations.filter(op => !names.has(op.name)), ...ops];
// hh sets hhrole for visitors too; hhul was observed only in the signed-in session.
site.loginCookies = ['hhul'];
saveSite(parseSite(site));
"""


def install_recipes(argv, env):
    entry = Path(argv[1]).with_name("index.js")
    try:
        subprocess.run(
            [argv[0], "--input-type=module", "-e", INSTALL, str(entry)],
            input=json.dumps(OPERATIONS),
            encoding="utf-8",
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        raise Access("API Anything · Не удалось установить операции сайта HH.ru") from None
