"""Champs de saisie : barre d'URL (action principale), recherche, sélecteurs."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QLineEdit,
                               QWidget)

from theme import HEIGHT, LAYOUT, SPACE, T, icon

LAYOUT_GAP = LAYOUT["field_gap"]
from ui.components.buttons import icon_button


class UrlBar(QLineEdit):
    """Zone d'URL pleine largeur : l'action principale de l'application."""

    def __init__(self, placeholder: str = "Collez une URL, ou glissez un fichier ici…", parent=None):
        super().__init__(parent)
        self.setObjectName("url_bar")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setMinimumHeight(HEIGHT["control"] + SPACE["sm"])
        self.setAccessibleName("URL à télécharger")


class SearchField(QLineEdit):
    """Champ de recherche avec icône et bouton d'effacement."""

    def __init__(self, placeholder: str = "Rechercher…", parent=None, width: int = 220):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setMinimumWidth(width)
        self.setFixedHeight(HEIGHT["field"])
        act = QAction(icon("search", T("text3"), 16), "", self)
        act.setEnabled(False)
        self.addAction(act, QLineEdit.ActionPosition.LeadingPosition)


class SelectField(QComboBox):
    """Liste déroulante homogène (largeur minimale, hauteur de champ)."""

    def __init__(self, parent=None, width: int = 130, items=()):
        super().__init__(parent)
        self.setMinimumWidth(width)
        self.setFixedHeight(HEIGHT["field"])
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        for it in items:
            label, data = it if isinstance(it, (tuple, list)) else (it, it)
            self.addItem(label, data)


class PathField(QWidget):
    """Chemin + bouton « parcourir ». `line` reste un QLineEdit nu."""

    def __init__(self, placeholder: str = "Dossier de destination…", parent=None,
                 on_browse=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SPACE["sm"])
        self.line = QLineEdit()
        self.line.setPlaceholderText(placeholder)
        self.line.setClearButtonEnabled(True)
        self.line.setFixedHeight(HEIGHT["field"])
        lay.addWidget(self.line, 1)
        if on_browse is not None:
            btn = icon_button("folder", on_browse, tip="Choisir un dossier…")
            lay.addWidget(btn)
        self.setFocusProxy(self.line)
        # Raccourcis d'API pour les vues : setText/text/textChanged délégués.
        self.setText = self.line.setText
        self.text = self.line.text
        self.textChanged = self.line.textChanged
        self.setReadOnly = self.line.setReadOnly
        self.setEnabled = self.line.setEnabled  # noqa: F811 (délégation volontaire)


def form_layout(parent=None) -> QFormLayout:
    """QFormLayout aligné à gauche, espacé sur la grille de 8 px.

    Les libellés alignés à droite (défaut Qt sous Fusion) cassaient l'axe de
    lecture ; on garde une colonne de libellés fixe et lisible.
    """
    f = QFormLayout(parent)
    f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    f.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
    f.setHorizontalSpacing(SPACE["lg"])
    f.setVerticalSpacing(LAYOUT_GAP)
    f.setContentsMargins(0, 0, 0, 0)
    return f
