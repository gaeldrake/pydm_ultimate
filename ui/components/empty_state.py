"""État vide actionnable : icône, titre, explication, appel à l'action."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout

from theme import HEIGHT, SPACE, T, icon
from ui.components.buttons import button


class EmptyState(QFrame):
    """Bloc centré affiché quand il n'y a rien à montrer — toujours avec une issue."""

    def __init__(self, icon_name: str = "inbox", title: str = "Rien à afficher",
                 text: str = "", action_text: str = "", on_action=None, parent=None):
        super().__init__(parent)
        self.setObjectName("empty_state")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["2xl"], SPACE["lg"], SPACE["2xl"], SPACE["lg"])
        lay.setSpacing(SPACE['md'])
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        head = QLabel()
        head.setPixmap(icon(icon_name, T("text3"), HEIGHT["icon_xl"]).pixmap(
            HEIGHT["icon_xl"], HEIGHT["icon_xl"]))
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(head)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("empty_title")
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title_lbl)

        self.text_lbl = QLabel(text)
        self.text_lbl.setObjectName("empty_text")
        self.text_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_lbl.setWordWrap(True)
        self.text_lbl.setMinimumWidth(240)     # longueur de ligne lisible
        self.text_lbl.setVisible(bool(text))
        lay.addWidget(self.text_lbl)

        self.action_btn = button(action_text, "secondary", on_action,
                                 tip=action_text) if action_text else None
        if self.action_btn is not None:
            lay.addWidget(self.action_btn, 0, Qt.AlignmentFlag.AlignHCenter)

    def resizeEvent(self, event):
        """Largeur fixée → repli déterministe ; hauteur = hauteur de repli réelle.

        Sans cela un `QLabel` à retour à la ligne reçoit la hauteur de son
        `sizeHint` non replié et les lignes se chevauchent.
        """
        super().resizeEvent(event)
        if not self.text_lbl.text():
            return
        width = max(240, min(460, self.width() - 64))
        if self.text_lbl.width() != width:
            self.text_lbl.setFixedWidth(width)
        needed = self.text_lbl.heightForWidth(width)
        if needed > 0 and self.text_lbl.minimumHeight() != needed:
            self.text_lbl.setMinimumHeight(needed)
            self.text_lbl.setMaximumHeight(needed)

    # Compatibilité : l'ancien code exposait un QLabel texte.
    def setText(self, text: str) -> None:      # noqa: N802 (API Qt)
        self.text_lbl.setText(text)
        self.text_lbl.setVisible(bool(text))
