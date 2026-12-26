"""Zone de glisser-déposer (le style bascule par nom d'objet, pas en ligne)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QLabel

from utils import extract_urls
from theme import HEIGHT, SPACE


def urls_from_mime(mime) -> list:
    text = "\n".join(u.toString() for u in mime.urls()) if mime.hasUrls() else ""
    if mime.hasText():
        text += "\n" + mime.text()
    return extract_urls(text)


class DropZone(QLabel):
    """Accepte une ou plusieurs URLs (texte ou fichiers glissés)."""

    urls_dropped = Signal(list)

    def __init__(self, parent=None, text: str = "Glissez-déposez une ou plusieurs URLs ici"):
        super().__init__(parent)
        self.setObjectName("drop_zone")
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(HEIGHT["row"] + SPACE["md"])
        self.setText(text)
        self.setAccessibleName("Zone de glisser-déposer")

    def _mode(self, active: bool) -> None:
        name = "drop_zone_active" if active else "drop_zone"
        if self.objectName() != name:
            self.setObjectName(name)
            self.style().unpolish(self)
            self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()
            self._mode(True)

    def dragLeaveEvent(self, event) -> None:
        self._mode(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._mode(False)
        urls = urls_from_mime(event.mimeData())
        if urls:
            self.urls_dropped.emit(urls)
        event.acceptProposedAction()
