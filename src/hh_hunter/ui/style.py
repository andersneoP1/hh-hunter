"""Palette and original scalable line artwork for the native Qt interface."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

DARK = dict(
    bg="#101419",
    panel="#171d24",
    side="#13181f",
    raised="#202831",
    line="#2a333e",
    text="#f0f5fb",
    muted="#98a9ba",
    dim="#778b9c",
    accent="#52ddbc",
    soft="#163832",
    hover="#25433f",
    blue="#80b7ff",
    warn="#efba74",
    red="#ff8d8e",
)
LIGHT = dict(
    bg="#f1f5f8",
    panel="#ffffff",
    side="#f9fbfc",
    raised="#e9eff4",
    line="#d9e2e8",
    text="#182533",
    muted="#526779",
    dim="#6b8190",
    accent="#007a65",
    soft="#daf4ed",
    hover="#c1e9de",
    blue="#2266b1",
    warn="#995606",
    red="#b9323d",
)

PATHS = {
    "chevron": "M9 5l7 7-7 7",
    "expanded": "M5 9l7 7 7-7",
    "home": "M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z",
    "search": "M16 16l5 5 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0",
    "layers": "M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5",
    "filter": "M3 6h4m4 0h10 M3 12h11m4 0h3 M3 18h3m4 0h11 M7 4h4v4H7z M14 10h4v4h-4z M6 16h4v4H6z",
    "queue": "M8 5h13M8 12h13M8 19h9M3 5h1M3 12h1M3 19h1",
    "resume": "M5 2h10l4 4v16H5z M14 2v5h5 M9 11h6M9 15h6 M9 18h3",
    "mail": "M2 5h20v14H2z M2 6l10 7L22 6",
    "ai": "M4 5h16v14H4z M9 9h6v6H9z M8 2v3M16 2v3M8 19v3M16 19v3M1 9h3M1 15h3M20 9h3M20 15h3",
    "history": "M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l4 2",
    "stats": "M3 20h18 M5 16v-6 M12 16V4 M19 16V7",
    "log": "M2 4h20v16H2z M6 9l3 3-3 3 M12 15h5",
    "settings": "M12 8a4 4 0 1 1 0 8 4 4 0 1 1 0-8 M9 2h6l.6 3 2 1.2 3-.7 2 4-2.2 2v1.5l2 2-2 4-3-.6-2 1.2L15 22H9l-.6-2.6-2-1.2-3 .7-2-4 2.2-2v-1.5l-2-2 2-4 3 .7 2-1.2z",
    "play": "M6 4l13 8-13 8z",
    "pause": "M8 5v14 M16 5v14",
    "stop": "M5 5h14v14H5z",
    "check": "M4 12l5 5L20 6",
    "send": "M2 11l20-9-8 20-3-8z M11 14L21 3",
    "arrow": "M4 12h16 M14 6l6 6-6 6",
    "plus": "M12 4v16 M4 12h16",
    "close": "M5 5l14 14M5 19L19 5",
    "download": "M12 3v12M7 10l5 5 5-5 M3 16v5h18v-5",
    "copy": "M8 8h13v13H8z M4 16H3V3h13v1",
    "open": "M13 3h8v8 M21 3L10 14 M10 5H4v15h15v-6",
}


def graphic(name, color, size=20):
    if name == "logo":
        inner = '<rect width="24" height="24" rx="6" fill="#52ddbc"/><path d="M5 17 10 7h3L8 17zm6.5 0L16 8h3l-4.5 9z" fill="#102927"/><path d="M7 13h8" stroke="#102927" stroke-width="2.4"/>'
    else:
        inner = f'<path d="{PATHS[name]}" stroke="{color}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{inner}</svg>'
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pm.setDevicePixelRatio(2)
    return pm


def icon(name, color="#99aaba", size=20):
    return QIcon(graphic(name, color, size))


def sheet(c):
    from pathlib import Path

    icons = Path(__file__).with_name("icons").as_posix()
    return """
    QWidget {{ color:{text}; font-family:'Segoe UI'; font-size:13px; }}
    QMainWindow,QDialog,QWizard, QWidget#base, QScrollArea {{background:{bg}; border:none}}
    QScrollArea > QWidget > QWidget {{background:transparent}}
    QFrame#sidebar {{background:{side};border:none;border-right:1px solid {line};}}
    QFrame#sidebar QScrollArea {{background:{side};}}
    QFrame#top {{background:{bg};border:none;border-bottom:1px solid {line}}}
    QFrame#card {{background:{panel}; border:1px solid {line}; border-radius:12px;}}
    QFrame#separator {{ background:{line}; max-height:1px; min-height:1px;}}
    QLabel {{background:transparent;border:none}}
    QLabel[kind="title"] {{font-size:22px;font-weight:700}}
    QLabel[kind="metric"] {{font-size:26px;font-weight:600}}
    QLabel[kind="head"] {{font-size:15px;font-weight:600;}}
    QLabel[kind="brand"] {{font-size:19px;font-weight:700;}}
    QLabel[kind="muted"] {{color:{muted};font-size:12px;}}
    QLabel[kind="sub"] {{color:{muted};font-size:11px;font-weight:600;}}
    QLabel[kind="accent"] {{color:{accent};font-weight:600;}}
    QLabel[kind="badge"] {{color:{accent};background:{soft};border-radius:6px;padding:5px 9px;font-size:12px;}}
    QPushButton {{border-radius:8px; padding:5px 11px; background:{raised};border:1px solid {line}; font-weight:500;min-height:20px;}}
    QPushButton:hover {{border-color:{dim};}}
    QPushButton:pressed {{background:{soft};}}
    QPushButton[kind="primary"]:enabled {{background:#52ddbc;color:#0b3028;border-color:#52ddbc;font-weight:600;}}
    QPushButton[kind="primary"]:enabled:hover {{background:#76eaca;}}
    QPushButton[kind="primary"]:enabled:pressed {{background:#51bc9b;}}
    QPushButton[kind="link"] {{background:transparent;color:{accent};border:1px solid transparent;padding:3px 6px;}}
    QPushButton[kind="link"]:hover {{background:{soft};}}
    QPushButton[kind="danger"]:enabled {{color:{red};}}
    QPushButton[kind="fold"] {{text-align:left;color:{text};background:{panel};font-weight:600;padding:7px 10px;}}
    QPushButton[kind="fold"]:hover {{background:{raised};}}
    QPushButton[kind="fold"]:checked {{background:{soft};color:{accent};}}
    QPushButton[kind="nav"] {{background:transparent;color:{muted};text-align:left;border:1px solid transparent;padding:0 10px;font-size:13px;}}
    QPushButton[kind="nav"]:hover {{background:{raised};color:{text};}}
    QPushButton[kind="nav"]:checked {{color:{accent};background:{soft};font-weight:600;}}
    QPushButton:focus, QPushButton[kind]:focus {{border:1px solid {accent};}}
    QPushButton[kind="primary"]:focus {{border:1px solid {text};}}
    QPushButton:disabled, QPushButton[kind]:disabled {{color:{dim};background:transparent;border-color:transparent;}}
    QPushButton::menu-indicator {{image:url("{icons}/down.svg");subcontrol-position:right center;width:13px;height:13px;}}
    QPushButton:has-menu {{padding-right:21px;}}
    QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QTextEdit,QListWidget,QTableWidget,QTreeWidget {{
        background:{panel}; border:1px solid {line}; border-radius:6px; padding:5px 8px; selection-background-color:{hover};selection-color:{text};}}
    QComboBox, QLineEdit, QSpinBox,QDoubleSpinBox {{min-height:20px}}
    QComboBox {{padding-right:24px;}}
    QComboBox QLineEdit {{border:none;padding:0;background:transparent;}}
    QSpinBox,QDoubleSpinBox {{padding-right:21px;}}
    QComboBox::drop-down {{width:23px;border:none;}}
    QComboBox::down-arrow,QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {{image:url("{icons}/down.svg");width:13px;height:13px;}}
    QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {{image:url("{icons}/up.svg");width:13px;height:13px;}}
    QSpinBox::up-button,QDoubleSpinBox::up-button,QSpinBox::down-button,QDoubleSpinBox::down-button {{width:19px;border:none;}}
    QCheckBox::indicator {{width:15px;height:15px;border-radius:4px;border:1px solid {muted};background:{raised};}}
    QCheckBox::indicator:checked {{image:url("{icons}/check.svg");background:#52ddbc;border-color:#52ddbc;}}
    QComboBox QAbstractItemView, QMenu {{background:{raised};color:{text};border:1px solid {line};selection-background-color:{hover};}}
    QMenu::item {{padding:7px 15px;}}
    QMenu::item:selected {{background:{hover}}}
    QCheckBox::indicator:focus,QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus,QListWidget:focus,QTableWidget:focus {{border:1px solid {accent};}}
    QTableWidget {{padding:0px;gridline-color:{line};alternate-background-color:{side};outline:none}}
    QTableWidget::item {{border-bottom:1px solid {line};padding:3px 7px;}}
    QHeaderView {{background:{panel}}}
    QHeaderView::section,QTableCornerButton::section {{background:{raised};color:{muted};border:none;padding:8px 10px;font-weight:600;font-size:12px;}}
    QListWidget::item {{padding:6px 8px;border-radius:6px;}}
    QListWidget::item:selected {{background:{soft};color:{accent};}}
    QProgressBar {{background:{raised};border:none;border-radius:2px;max-height:4px;min-height:4px;}}
    QProgressBar::chunk {{background:{accent};border-radius:2px;}}
    QCheckBox {{spacing:7px;padding:3px 0;}}
    QTabWidget::pane {{border:none;background:transparent;}}
    QTabBar::tab {{padding:7px 12px;color:{muted};border-bottom:2px solid {line};}}
    QTabBar::tab:hover {{color:{text};}}
    QTabBar::tab:selected {{color:{text};font-weight:600;border-bottom:2px solid {accent};}}
    QScrollBar:vertical {{background:transparent;width:10px;margin:0;}}
    QScrollBar:horizontal {{background:transparent;height:10px;margin:0;}}
    QScrollBar::handle {{background:{line};border-radius:3px;min-height:25px;min-width:25px;}}
    QScrollBar::handle:hover {{background:{dim}}}
    QScrollBar::add-line,QScrollBar::sub-line {{height:0;width:0;}}
    QScrollBar::add-page,QScrollBar::sub-page {{background:transparent;}}
    QToolTip {{color:{text};background:{raised};border:1px solid {line};padding:5px;}}
    QSplitter::handle {{background:transparent;}}
    """.format(icons=icons, **c)
