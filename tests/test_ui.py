import os
import time

import pytest
from PySide6 import QtWidgets as W

from hh_hunter.config import prepare
from hh_hunter.models import DEMO, Profile
from hh_hunter.ui.catalog import Details
from hh_hunter.ui.main_window import Window


@pytest.fixture(scope="session")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return W.QApplication.instance() or W.QApplication([])


@pytest.fixture
def window(tmp_path, app):
    w = Window(prepare(tmp_path), True)
    w.show()
    app.processEvents()
    yield w
    w.close()
    app.processEvents()


def test_pages_and_run(window, app):
    w = window
    for i, b in enumerate(w.nav):
        if not b.isHidden():
            b.click()
            app.processEvents()
            assert w.index == i
    w.go(2)
    assert w.page.form.read() == w.profile()
    w.page.form.widgets["use_ai"].setChecked(False)
    w.page.form.widgets["name"].setText("Отладка")
    assert w.page.save()
    assert w.db.items(Profile)[0].name == "Отладка"
    w.go(0)
    w.run_btn.click()
    deadline = time.time() + 6
    while w.worker and time.time() < deadline:
        app.processEvents()
        time.sleep(0.015)
    assert not w.worker and len(w.db.jobs(DEMO)) == 8
    w.go(1)
    assert w.page.t.rowCount() == 8
    assert all(w.page.t.item(i, 7).text() == "—" for i in range(8))
    d = Details(w, w.db.jobs(DEMO)[0])
    d.letter.setPlainText("private data")
    d.save()
    d.close()
    w.go(10)
    assert "private data" not in (w.root / "logs" / "hunter.log").read_text(encoding="utf-8")
    assert w.page.events.rowCount() > 0
