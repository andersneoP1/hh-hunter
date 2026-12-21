import json

from openpyxl import load_workbook

from hh_hunter.database import Store
from hh_hunter.models import LIVE, Profile, Vacancy
from hh_hunter.services.statistics import export, summarize


def test_export(tmp_path):
    db = Store(tmp_path / "db")
    p = db.items(Profile)[0]
    db.register(Vacancy(id="1", title="=2+2"), p, "", "session")
    rows = db.jobs(LIVE)
    assert summarize(rows)["Найдено"] == 1
    for ext in ("json", "csv", "xlsx"):
        export(tmp_path / ("report." + ext), rows)
    assert "'=2+2" in (tmp_path / "report.csv").read_text("utf-8-sig")
    assert load_workbook(tmp_path / "report.xlsx").active["D2"].value == "'=2+2"
    assert (
        json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["jobs"][0]["Вакансия"]
        == "=2+2"
    )
