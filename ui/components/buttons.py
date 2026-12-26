"""Boutons : quatre intentions, une seule source de style (QSS)."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QPushButton

from theme import HEIGHT, T, icon

_OBJECT = {
    "primary": "btn_primary",
    "secondary": "btn_secondary",
    "ghost": "btn_ghost",
    "danger": "btn_danger",
    "success": "btn_success",
    "card": "btn_card",
    "card_danger": "btn_card_danger",
}


def button(text: str = "", kind: str = "secondary", callback=None, parent=None,
           tip: str = "", icon_name: str = None, height: int = None,
           compact: bool = False) -> QPushButton:
    """Bouton étiqueté. `kind` : primary | secondary | ghost | danger | success."""
    btn = QPushButton(text, parent)
    btn.setObjectName(_OBJECT.get(kind, "btn_secondary"))
    btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    if tip:
        btn.setToolTip(tip)
    if callback is not None:
        btn.clicked.connect(callback)
    if icon_name:
        fg = T("accent_text") if kind in ("primary", "success") else T("text2")
        if kind == "danger":
            fg = T("error")
        btn.setIcon(icon(icon_name, fg, HEIGHT["icon_sm"]))
        btn.setIconSize(QSize(HEIGHT["icon_sm"], HEIGHT["icon_sm"]))
    if compact:
        btn.setFixedHeight(HEIGHT["compact"])
    elif height:
        btn.setFixedHeight(height)
    return btn


def icon_button(icon_name: str, callback=None, parent=None, tip: str = "",
                size: int = HEIGHT["control"], color: str = None,
                icon_size: int = HEIGHT["icon"]) -> QPushButton:
    """Bouton carré, icône seule (obligatoirement avec une infobulle)."""
    btn = QPushButton(parent)
    btn.setObjectName("btn_icon")
    btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn.setIcon(icon(icon_name, color or T("text2"), icon_size))
    btn.setIconSize(QSize(icon_size, icon_size))
    btn.setFixedSize(size, size)
    if tip:
        btn.setToolTip(tip)
    btn.setAccessibleName(tip or icon_name)
    if callback is not None:
        btn.clicked.connect(callback)
    return btn
