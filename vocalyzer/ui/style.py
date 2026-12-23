"""Couleurs, icônes et feuille de style du thème noir, sur verre dépoli : vert = activé, rouge = désactivé."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ON, ON_HI, ON_LO = "#22C55E", "#7BF5A5", "#12813B"          # activé
OFF, OFF_HI, OFF_LO = "#EF4444", "#FF9B9B", "#8E1D1D"      # désactivé
VIOLET, BLUE = "#A855F7", "#38A3FF"
OK, WARN, BAD, DIM, TEXT = "#34D86F", "#FF9A3D", "#FF5757", "#B4B7BE", "#FFFFFF"
IMAGES = Path(__file__).parent / "images"

_P = {   # tracés 24×24, trait de 1,7
    "accueil": "M3 11 12 3.500 21 11M5.500 9.500V20h4.500v-6h4v6h4.500V9.500",
    "micro": "M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3M8.500 21h7",
    "onde": "M3 10v4M7 6.500v11M11 3.500v17M15 8v8M19 5.500v13M22 11v2",
    "voix": "M4 4.500h4v15H4ZM10 4.500h4v15h-4ZM16 5.500l3.500-1 3 14.500-3.500 1Z",
    "creer": "M8 6a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0ZM4.500 11a6.500 6.500 0 0 0 10 5.500M11 17.500V21M19 13v7M15.500 16.500h7",
    "reglages": "M6 3v7M6 14v7M12 3v3M12 10v11M18 3v10M18 17v4M3.500 12h5M9.500 8h5M15.500 15h5",
    "grille": "M4 4h6.500v6.500H4ZM13.500 4H20v6.500h-6.500ZM4 13.500h6.500V20H4ZM13.500 13.500H20V20h-6.500Z",
    "haut-parleur": "M3 9.500v5h4l5 4.500V5L7 9.500ZM15.500 9a4 4 0 0 1 0 6M18.500 6.500a8 8 0 0 1 0 11",
    "courbe": "M4 4v16h16M7.500 15l4-4.500 3 2.500 5-6.500M15.500 6.500h4v4",
    "engrenage": "M12 8.700a3.300 3.300 0 1 0 0 6.600 3.300 3.300 0 0 0 0-6.600ZM10.300 3h3.400l.5 2.600 1.700.9 2.500-.9 1.700 2.900-2 1.800v1.900l2 1.800-1.700 2.900-2.500-.9-1.700.9-.5 2.600h-3.400l-.5-2.600-1.700-.9-2.500.9L3.900 14l2-1.800v-1.900l-2-1.800 1.700-2.900 2.500.9 1.700-.9Z",
    "diagnostic": "M2.500 12.500h4l2.500-7 4.500 13 2.800-8 1.500 2h3.700",
    "eclair": "M13.500 2.500 5 13.500h6l-1.500 8 9-11.500h-6.200Z",
    "diamant": "M6.500 4h11L22 9.500 12 20.500 2 9.500ZM2 9.500h20M9 9.500l3 11 3-11M6.500 4 9 9.500 12 4l3 5.500L17.500 4",
    "perso": "M12 12.500a4.200 4.200 0 1 0 0-8.400 4.200 4.200 0 0 0 0 8.400ZM4 20.500c.8-4 4-5.500 8-5.500s7.200 1.500 8 5.500",
    "echange": "M3.500 8.500h16M16 4.500l4 4-4 4M20.500 16h-16M8 12l-4 4 4 4",
    "ecran": "M3.500 4.500h17v11.500h-17ZM12 16v4M8 20h8",
    "chrono": "M12 7a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM12 10.500V14l2 1.500M10 3h4M12 3v4M18 6.500l1.500 1.500",
    "coche": "M5 12.500l4.700 4.700L19.500 7.500",
    "valide": "M12 2.500a9.500 9.500 0 1 0 0 19 9.500 9.500 0 0 0 0-19ZM7.500 12.300l3.200 3.200 6-6.500",
    "reduire": "M5 12h14", "agrandir": "M5.500 5.500h13v13h-13Z", "fermer": "M5.500 5.500l13 13M18.500 5.500l-13 13",
    "fleche": "M6 9.500l6 6 6-6",
}


@lru_cache(256)
def pixmap(name: str, color: str = TEXT, size: int = 22, dpr: float = 2.0, width: float = 1.7) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{_P[name]}" fill="none" '
           f'stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(pm.rect()))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str = TEXT, size: int = 22) -> QIcon:
    ic = QIcon(pixmap(name, color, size))
    ic.addPixmap(pixmap(name, color, size), QIcon.Selected)     # sans la teinte grise automatique
    return ic


_UI = Path(__file__).parent.as_posix()
_PRIM = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #27C565,stop:1 #12803A)"
_STOP = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #EA4A4A,stop:1 #9C2020)"
QSS = f"""
* {{ font-family: 'Segoe UI Variable Text','Segoe UI','Noto Sans','DejaVu Sans'; font-size: 13px; color: {TEXT}; }}
QDialog, QMessageBox {{ background: #0E0F11; }}
#page, QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: transparent; border: none; }}
#title {{ font-size: 24px; font-weight: 700; }}
#dim {{ color: {DIM}; }}
#value {{ font-size: 20px; font-weight: 700; }}
#card {{ background: rgba(8,9,11,140); border: 1px solid rgba(255,255,255,38); border-radius: 13px; }}
#cardtitle {{ font-size: 15px; font-weight: 700; }}
#sep {{ background: rgba(255,255,255,30); border: none; }}
#nav {{ background: transparent; border: none; outline: 0; }}
#nav::item {{ padding: 0 12px; margin: 2px 0; border-radius: 9px; border: 1px solid transparent; font-size: 14px; }}
#nav::item:hover:!selected {{ background: rgba(255,255,255,22); }}
#nav::item:selected {{ color: white; font-weight: 600; background: {_PRIM}; border: 1px solid {ON_HI}; }}
#winbtn {{ background: transparent; border: none; border-radius: 8px; padding: 0; min-width: 40px; min-height: 34px; }}
#winbtn:hover {{ background: rgba(255,255,255,34); }}
#winclose {{ background: transparent; border: none; border-radius: 8px; padding: 0; min-width: 40px; min-height: 34px; }}
#winclose:hover {{ background: #D7263D; }}
QListWidget, QTableWidget, QPlainTextEdit {{ background: rgba(0,0,0,120); border: 1px solid rgba(255,255,255,30); border-radius: 10px; padding: 4px; outline: 0; gridline-color: rgba(255,255,255,18); }}
QListWidget::item {{ padding: 9px 10px; border-radius: 7px; }}
QListWidget::item:selected, QTableWidget::item:selected {{ background: rgba(34,197,94,120); color: white; }}
QListWidget::item:hover:!selected {{ background: rgba(255,255,255,22); }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: rgba(255,255,255,18); border: none; padding: 7px; color: {DIM}; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QPushButton {{ background: rgba(255,255,255,20); border: 1px solid rgba(255,255,255,48); border-radius: 9px; padding: 8px 14px; }}
QPushButton:hover {{ background: rgba(255,255,255,40); border-color: rgba(255,255,255,120); }}
QPushButton:pressed {{ background: rgba(255,255,255,14); }}
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QKeySequenceEdit:focus {{ border: 1px solid #FFFFFF; }}
QPushButton:disabled {{ color: #7C7F86; background: rgba(255,255,255,8); border-color: rgba(255,255,255,18); }}
QPushButton:checked {{ background: {_STOP}; border-color: {OFF_HI}; }}
QPushButton#primary {{ background: {_PRIM}; border: 1px solid {ON_HI}; color: white; font-weight: 700; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #35DB78,stop:1 #179A48); }}
QPushButton#primary:disabled {{ background: rgba(255,255,255,14); color: #7C7F86; border-color: transparent; }}
QPushButton#primary[arret="true"] {{ background: {_STOP}; border-color: {OFF_HI}; }}
QPushButton#neon {{ background: rgba(255,255,255,18); border: 1px solid rgba(255,255,255,90); font-size: 14px; padding: 9px 16px; }}
QPushButton#neon:hover {{ background: rgba(255,255,255,44); }}
QComboBox, QLineEdit, QSpinBox, QKeySequenceEdit {{ background: rgba(0,0,0,130); border: 1px solid rgba(255,255,255,38); border-radius: 8px; padding: 7px 10px; selection-background-color: {ON}; }}
#voix {{ font-size: 18px; font-weight: 700; padding: 4px 10px; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{_UI}/fleche.svg"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: #121316; border: 1px solid #4A4D55; selection-background-color: #166534; outline: 0; font-size: 13px; }}
QSlider::groove:horizontal {{ height: 4px; background: rgba(255,255,255,45); border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {ON_LO},stop:1 {ON}); border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal:disabled {{ background: rgba(255,255,255,30); }} QSlider::handle:horizontal:disabled {{ background: #7C7F86; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1.5px solid {OFF}; background: rgba(150,25,25,70); }}
QCheckBox::indicator:checked {{ background: {ON}; border-color: {ON_HI}; image: url("{_UI}/coche.svg"); }}
QProgressBar {{ background: rgba(0,0,0,120); border: 1px solid rgba(255,255,255,30); border-radius: 7px; height: 14px; text-align: center; color: white; font-size: 11px; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {ON},stop:1 {ON_HI}); border-radius: 6px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,48); border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QToolTip {{ background: #16171A; color: white; border: 1px solid rgba(255,255,255,90); padding: 5px; }}
"""
