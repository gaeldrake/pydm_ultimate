"""En-tête de page : titre, sous-titre (compteurs) et actions à droite."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from themes import HEIGHT, T, icon


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", icon_name: str = None, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(HEIGHT["header"])
        # `Maximum` : l'en-tête garde sa hauteur naturelle même quand la page
        # n'a pas de zone extensible (table vide, liste masquée…).
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)

        if icon_name:
            glyph = QLabel()
            glyph.setPixmap(icon(icon_name, T("accent"), 22).pixmap(22, 22))
            glyph.setFixedSize(26, 26)
            glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box = QVBoxLayout()
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
            box.addStretch(1)
            row.addLayout(box)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(2)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("page_title")
        self.subtitle_lbl = QLabel(subtitle)
        self.subtitle_lbl.setObjectName("page_subtitle")
        self.subtitle_lbl.setVisible(bool(subtitle))
        texts.addWidget(self.title_lbl)
        texts.addWidget(self.subtitle_lbl)
        row.addLayout(texts)
        row.addStretch(1)

        self._actions = QHBoxLayout()
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSpacing(8)
        row.addLayout(self._actions)

    def add_action(self, widget):
        self._actions.addWidget(widget)
        return widget

    def set_subtitle(self, text: str) -> None:
        self.subtitle_lbl.setText(text)
        self.subtitle_lbl.setVisible(bool(text))
