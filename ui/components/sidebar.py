"""Éléments de la barre latérale : item de navigation, titres, pastilles service."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from theme import HEIGHT, LAYOUT, T, icon
from ui.components.buttons import button


def nav_item(icon_name: str, label: str, callback=None, tip: str = "") -> QPushButton:
    """Item de navigation : icône + libellé, sélection par nom d'objet."""
    btn = QPushButton(label)
    btn.setObjectName("nav_item")
    btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    btn.setIcon(icon(icon_name, T("text2"), HEIGHT["icon"]))
    btn.setIconSize(QSize(HEIGHT["icon"], HEIGHT["icon"]))
    btn.setFixedHeight(HEIGHT["nav"])
    btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    btn.setAccessibleName(label)
    if tip:
        btn.setToolTip(tip)
    if callback is not None:
        btn.clicked.connect(callback)
    return btn


def section_label(text: str, caption: bool = False) -> QLabel:
    """Titre de section.

    ``caption=True`` donne la variante légende (12 px / 500, capitales
    espacées) utilisée dans la barre latérale, où le titre 18 px serait
    disproportionné. Les pages gardent le titre de section (18 px / 600).
    """
    lbl = QLabel(text.upper() if caption else text)
    lbl.setObjectName("section_caption" if caption else "section_label")
    return lbl


class ServiceRow(QWidget):
    """Ligne « pastille + service » de la section État des services."""

    def __init__(self, text: str = "", state: str = "off", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(LAYOUT['label_gap'])
        self.dot = QLabel("●")
        self.text_lbl = QLabel(text)
        self.text_lbl.setObjectName("label_meta")
        self.text_lbl.setWordWrap(True)
        self.setMinimumHeight(24)
        lay.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.text_lbl, 1)
        self.set_state(state, text)

    def set_state(self, state: str, text: str = None) -> None:
        name = {"on": "service_dot_on", "warn": "service_dot_warn"}.get(state, "service_dot_off")
        if self.dot.objectName() != name:
            self.dot.setObjectName(name)
            self.dot.style().unpolish(self.dot)
            self.dot.style().polish(self.dot)
        if text is not None:
            self.text_lbl.setText(text)


def service_row(text: str = "", state: str = "off") -> ServiceRow:
    return ServiceRow(text, state)


def tool_row(*buttons: QPushButton) -> QWidget:
    """Rangée compacte de boutons icône (bas de la barre latérale)."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(LAYOUT['label_gap'])
    for b in buttons:
        lay.addWidget(b)
    lay.addStretch(1)
    return w


__all__ = ["nav_item", "section_label", "service_row", "ServiceRow", "tool_row", "button"]
