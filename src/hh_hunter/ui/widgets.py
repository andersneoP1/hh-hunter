from PySide6 import QtWidgets as W
from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QFontMetrics, QIcon

from ..api.transport import Control, Problem, Stopped
from .style import graphic, icon


def box(parent=None, horizontal=False, margin=0, space=10):
    cls = W.QHBoxLayout if horizontal else W.QVBoxLayout
    layout = cls(parent)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(space)
    return layout


def row(*items, space=9):
    layout = box(horizontal=True, space=space)
    for x in items:
        if x is None:
            layout.addStretch()
        elif isinstance(x, W.QLayout):
            layout.addLayout(x)
        else:
            layout.addWidget(x)
    return layout


def card(margin=18, space=10):
    w = W.QFrame()
    w.setObjectName("card")
    return w, box(w, margin=margin, space=space)


def label(text="", kind="", wrap=False):
    w = W.QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(str(text))
    w.setProperty("kind", kind)
    w.setWordWrap(wrap)
    return w


def glyph(name, color, size=20):
    w = label()
    w.setPixmap(graphic(name, color, size))
    return w


def btn(text, fn=None, kind="", symbol=None):
    w = W.QPushButton(text)
    w.setProperty("kind", kind)
    w.setCursor(Qt.PointingHandCursor)
    w.setAutoDefault(False)
    if fn:
        w.clicked.connect(lambda checked=False: fn())
    if symbol:
        w.setIcon(icon(symbol, "#10332a" if kind == "primary" else "#859baa"))
        w.setIconSize(QSize(16, 16))
    return w


def disclosure(title, body):
    toggle = btn(title, kind="fold")
    toggle.setCheckable(True)
    arrows = icon("chevron", size=16)
    arrows.addPixmap(graphic("expanded", "#859baa", 16), QIcon.Normal, QIcon.On)
    toggle.setIcon(arrows)
    toggle.setIconSize(QSize(16, 16))
    body.hide()
    toggle.toggled.connect(body.setVisible)
    return toggle


def combo(values=(), current=None, editable=False):
    w = W.QComboBox()
    w.setEditable(editable)
    w.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    w.setMinimumContentsLength(8)
    for value in values:
        if isinstance(value, tuple):
            w.addItem(*value)
        else:
            w.addItem(str(value), value)
    index = w.findData(current)
    if index >= 0:
        w.setCurrentIndex(index)
    elif editable and current:
        w.setCurrentText(current)
    return w


def scroll(widget):
    s = W.QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(widget)
    s.setFrameShape(W.QFrame.NoFrame)
    return s


def table(columns):
    w = W.QTableWidget(0, len(columns))
    w.setHorizontalHeaderLabels(columns)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(35)
    w.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    w.setShowGrid(False)
    w.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(W.QAbstractItemView.SelectRows)
    w.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
    w.setTextElideMode(Qt.ElideRight)
    w.setWordWrap(False)
    return w


class SortedItem(W.QTableWidgetItem):
    def __init__(self, text, rank):
        super().__init__(text)
        self.rank = rank

    def __lt__(self, other):
        return self.rank < other.rank


def fill(w, rows):
    sort = w.isSortingEnabled()
    w.setSortingEnabled(False)
    w.setRowCount(0)
    w.setRowCount(len(rows))
    for r, (key, values) in enumerate(rows):
        for c, x in enumerate(values):
            if isinstance(x, tuple):
                item = SortedItem(*x)
            else:
                item = W.QTableWidgetItem()
                item.setData(Qt.DisplayRole, x)
            item.setData(Qt.UserRole, key)
            item.setToolTip(item.text())
            w.setItem(r, c, item)
    w.setSortingEnabled(sort)


def selected(w):
    return [w.item(i.row(), 0).data(Qt.UserRole) for i in w.selectionModel().selectedRows()]


def short(w, text, width=250):
    w.setText(QFontMetrics(w.font()).elidedText(text, Qt.ElideRight, width))
    w.setToolTip(text)


def line():
    w = W.QFrame()
    w.setObjectName("separator")
    return w


def ask(parent, text, title="Подтверждение"):
    d = W.QMessageBox(parent)
    d.setWindowTitle(title)
    d.setTextFormat(Qt.PlainText)
    d.setText(text)
    ok = d.addButton("Подтвердить", W.QMessageBox.AcceptRole)
    cancel = d.addButton("Отмена", W.QMessageBox.RejectRole)
    d.setDefaultButton(cancel)
    d.exec()
    return d.clickedButton() == ok


class Worker(QThread):
    progress = Signal(object)

    def __init__(self, task):
        super().__init__()
        self.task = task
        self.control = Control()
        self.result = None
        self.error = ""
        self.cancelled = False

    def run(self):
        try:
            self.result = self.task(self.control, self.progress.emit)
            self.control.check()
        except Stopped:
            self.cancelled = True
        except Problem as e:
            self.error = str(e)
        except Exception as e:
            self.error = (
                f"Не удалось выполнить операцию ({type(e).__name__}). Проверьте данные и настройки."
            )
