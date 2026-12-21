"""Opt-in native Windows walkthrough with a synthetic resume and the local model."""

import time
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from hh_hunter.config import prepare
from hh_hunter.models import DEMO, Resume
from hh_hunter.ui.catalog import Details
from hh_hunter.ui.main_window import Window


def main():
    app = QApplication([])
    app.setStyle("Fusion")
    output = Path("docs/screenshots")
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        win = Window(prepare(Path(tmp)), True)
        win.setAttribute(Qt.WA_DontShowOnScreen)
        win.resize(1370, 840)
        win.show()

        def snap(widget, name):
            for _ in range(5):
                app.processEvents()
            if not widget.grab().save(str(output / (name + ".png"))):
                raise OSError("Screenshot failed")

        try:
            win.save_settings(context=3072, keep_alive="2m")
            p = win.profile()
            cv = Resume(
                name="Пример · Аналитик",
                text="Три года работаю аналитиком данных. Строю отчёты, оцениваю гипотезы и исследую поведение покупателей. Анализирую бизнес-процессы и проектирую интеграции.",
                skills="SQL, Excel, Python, Power BI, BPMN, UML, REST",
            )
            win.db.save(cv)
            p.name = "Аналитика"
            p.sort = "По соответствию"
            p.resume = cv.id
            p.threshold = 70
            p.salary_min = 90000
            p.forbidden = ["обязательные командировки"]
            p.mandatory = ["SQL"]
            p.titles = ["аналитик", "разработчик"]
            win.db.save(p)
            win.reload_profiles()
            win.go(0)
            win.run_btn.click()
            deadline = time.monotonic() + 360
            while win.worker and time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.025)
            assert not win.worker
            jobs = win.db.jobs(DEMO)
            print(win.latest, flush=True)
            print(
                [
                    (j["v"].title, j["status"], j["assessment"].score if j["assessment"] else None)
                    for j in jobs
                ],
                flush=True,
            )
            assert len(jobs) == 8 and any(j["assessment"] for j in jobs)
            if not any(j["queued"] for j in jobs):
                raise RuntimeError("No matching demo jobs")
            win.message.hide()
            for index, name in [
                (0, "home"),
                (1, "search"),
                (4, "queue"),
                (9, "statistics"),
                (7, "model"),
            ]:
                win.go(index)
                snap(win, name)
            j = next((j for j in jobs if j["queued"]), next(j for j in jobs if j["assessment"]))
            card = Details(win, j)
            card.setAttribute(Qt.WA_DontShowOnScreen)
            card.tabs.setCurrentIndex(1)
            card.show()
            snap(card, "assessment")
            card.close()
        finally:
            win.close()


if __name__ == "__main__":
    main()
