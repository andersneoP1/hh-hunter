import csv
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from ..models import ERROR, PREPARED, REJECT, SKIP, UNKNOWN


def summarize(jobs):
    scored = [j["assessment"].score for j in jobs if j["assessment"]]
    seconds = [j["seconds"] for j in jobs if j["seconds"]]
    sent = {j["vacancy"] for j in jobs if j["reply"] and j["reply"] != UNKNOWN}
    profile = Counter(j["profile_name"] for j in jobs)
    fit = Counter(j["profile_name"] for j in jobs if j["status"] == PREPARED or j["reply"])
    reasons = Counter(j["reason"] for j in jobs if j["status"] in (SKIP, REJECT))
    salary = Counter()
    for v in {j["vacancy"]: j["v"] for j in jobs}.values():
        bound = v.low or v.high
        if not bound:
            salary["Нет суммы"] += 1
        else:
            start = bound // 50000 * 50
            salary[
                f"{start}–{start + 50} тыс. {v.currency}"
                + {
                    "MONTH": "",
                    "HOUR": " / ч",
                    "SHIFT": " / смена",
                    "SERVICE": " / услуга",
                    "FLY_IN_FLY_OUT": " / вахта",
                }.get(v.pay_period, " / " + v.pay_period)
            ] += 1
    return {
        "Найдено": len({j["vacancy"] for j in jobs}),
        "Оценок": len(scored),
        "Подходят": sum(fit.values()),
        "Отсеяно": sum(reasons.values()),
        "Подготовлено": sum(j["status"] == PREPARED for j in jobs),
        "Отправлено": len(sent),
        "Приглашения": len({j["vacancy"] for j in jobs if j["reply"] == "Приглашение"}),
        "Отказы": len({j["vacancy"] for j in jobs if j["reply"] == "Отказ"}),
        "Ошибки": sum(j["status"] == ERROR for j in jobs),
        "Средний балл": round(sum(scored) / len(scored), 1) if scored else "—",
        "Анализ, с": round(sum(seconds) / len(seconds), 1) if seconds else "—",
        "Причины пропуска": dict(reasons),
        "Зарплаты": dict(salary),
        "Профили, %": {name: round(100 * fit[name] / n, 1) for name, n in profile.items()},
    }


def report_rows(jobs):
    for j in jobs:
        v = j["v"]
        yield {
            "Дата": datetime.fromtimestamp(j["created"]).isoformat(timespec="seconds"),
            "Профиль": j["profile_name"],
            "Источник": v.source,
            "Вакансия": v.title,
            "Компания": v.company,
            "Город": v.city,
            "Зарплата": v.salary,
            "Статус": j["status"],
            "Балл": j["assessment"].score if j["assessment"] else None,
            "Причина": j["reason"],
            "Ссылка": v.url,
        }


def safe_cell(value):
    if not isinstance(value, str):
        return value
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    return "'" + clean if clean.lstrip().startswith(("=", "+", "-", "@")) else clean


def export(path: Path, jobs):
    rows = list(report_rows(jobs))
    stats = summarize(jobs)
    if path.suffix.casefold() == ".json":
        path.write_text(
            json.dumps({"statistics": stats, "jobs": rows}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return
    grid = (
        [list(rows[0])] + [[safe_cell(value) for value in r.values()] for r in rows]
        if rows
        else [["Нет данных"]]
    )
    if path.suffix.casefold() == ".csv":
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=";").writerows(grid)
    elif path.suffix.casefold() == ".xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        sheet = wb.active
        sheet.title = "Вакансии"
        for record in grid:
            sheet.append(record)
        sheet.auto_filter.ref = sheet.dimensions
        tab = wb.create_sheet("Статистика")
        tab.append(["Показатель", "Группа", "Значение"])
        for name, value in stats.items():
            for key, number in value.items() if isinstance(value, dict) else [("", value)]:
                tab.append([name, safe_cell(key), number])
        for sh in (sheet, tab):
            sh.freeze_panes = "A2"
            for c in sh[1]:
                c.font = Font(name="Calibri", bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="126C63")
                sh.column_dimensions[get_column_letter(c.column)].width = 28
        wb.save(path)
    else:
        raise ValueError("Неподдерживаемый тип файла")
