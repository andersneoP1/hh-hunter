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


def test_first_run_and_settings(window, app):
    from hh_hunter.models import TEST, Resume, Template
    from hh_hunter.ui.login import Login
    from hh_hunter.ui.wizard import Wizard

    w = window
    wizard = Wizard(w)
    wizard.name.setText("Проверка")
    wizard.query.setText("QA;SQL")
    wizard.text.setPlainText("Вымышленное резюме")
    for _ in range(9):
        wizard.forward.click()
    assert w.profile().queries == ["QA", "SQL"]
    assert w.s.onboarded and w.s.mode == TEST and w.s.source == DEMO
    assert w.db.find(Resume, w.s.default_resume).text == "Вымышленное резюме"
    w.go(6)
    assert w.page.form.read() == w.db.items(Template)[0]
    w.go(7)
    assert w.page.form.read() == w.s
    w.go(11)
    assert w.page.form.read() == w.s
    w.page.form.widgets["theme"].setCurrentIndex(1)
    w.page.save()
    app.processEvents()
    assert w.db.settings().theme == "Светлая"
    dialog = Login(w)
    dialog.start()
    assert not dialog.server.isListening()
    dialog.close()


def test_restore(window):
    from hh_hunter.ui.settings import restore

    db = window.db
    file = db.backup(window.root / "backups")
    db.save(Profile(name="Extra"))
    restore(db, file)
    assert len(db.items(Profile)) == 3


def test_login_callback(window, app, monkeypatch):
    import socket

    from PySide6.QtGui import QDesktopServices

    from hh_hunter.ui.login import Login

    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: True)
    with socket.socket() as test_socket:
        test_socket.bind(("127.0.0.1", 0))
        port = test_socket.getsockname()[1]
    d = Login(window)
    d.fields["contact"].setText("example@example.org")
    d.fields["client_id"].setText("demo")
    d.fields["secret"].setText("demo")
    d.fields["redirect"].setText(f"http://127.0.0.1:{port}/callback")
    d.agree.setChecked(True)
    d.start()
    assert d.server.isListening()
    locations = []
    monkeypatch.setattr(d, "finish", locations.append)
    with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
        sock.sendall(b"GET /callback?code=demo HTTP/1.1\r\nHost: localhost\r\n\r\n")
        for _ in range(10):
            app.processEvents()
            time.sleep(0.01)
    assert locations and locations[0].endswith("/callback?code=demo")
    d.server.close()
    d.app_only.setChecked(True)
    assert d.fields["secret"].isHidden() and not d.fields["access"].isHidden()
    d.close()
