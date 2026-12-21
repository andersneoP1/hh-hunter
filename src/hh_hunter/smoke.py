"""Offline integration check executed inside the actual executable."""

import sys

from .api.transport import Control
from .models import DEMO, MANUAL, TEST
from .services.pipeline import Pipeline
from .services.statistics import export


def verify(window, app):
    from docx import Document
    from openpyxl import load_workbook

    from .services.documents import import_text
    from .ui.catalog import Details
    from .ui.login import Login
    from .ui.wizard import Wizard

    db = window.db
    if window.s.source != DEMO or window.s.mode != TEST:
        raise RuntimeError("Unsafe defaults")
    wizard = Wizard(window)
    if wizard.pages.count() != 9:
        raise RuntimeError("Wizard incomplete")
    Login(window).close()
    profile = window.profile()
    profile.use_ai = False
    Pipeline(db, None, Control()).run([profile])
    rows = db.jobs(DEMO)
    if len(rows) != 8 or any(r["status"] != MANUAL or r["queued"] for r in rows):
        raise RuntimeError("Unexpected demo result")
    for index in range(len(window.nav)):
        window.go(index)
        app.processEvents()
    Details(window, rows[0]).close()
    output = window.root / "exports"
    doc = Document()
    doc.add_paragraph("Проверка")
    doc.save(output / "test.docx")
    if import_text(output / "test.docx") != "Проверка":
        raise RuntimeError("DOCX import failed")
    export(output / "test.xlsx", rows)
    if load_workbook(output / "test.xlsx").active.max_row != 9:
        raise RuntimeError("Report failed")
    if sys.platform == "win32":
        window.vault.write({"test": True})
        if window.vault.read() != {"test": True}:
            raise RuntimeError("DPAPI unavailable")
        window.vault.clear()
