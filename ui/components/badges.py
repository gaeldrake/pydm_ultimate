"""Pastilles d'état et jetons d'information."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy

from models import DownloadStatus
from themes import FONT_MICRO, T


def status_color(status: DownloadStatus) -> str:
    """Couleur sémantique d'un statut de téléchargement."""
    return {
        DownloadStatus.DOWNLOADING:  T("info"),
        DownloadStatus.EXTRACTING:   T("playlist"),
        DownloadStatus.MERGING:      T("playlist"),
        DownloadStatus.COMPLETED:    T("success"),
        DownloadStatus.PAUSED:       T("warning"),
        DownloadStatus.FAILED:       T("error"),
        DownloadStatus.QUEUED:       T("text2"),
        DownloadStatus.WAITING:      T("text2"),
        DownloadStatus.CANCELLED:    T("text3"),
    }.get(status, T("text2"))


def status_pill_name(status: DownloadStatus) -> str:
    """Nom d'objet QSS (`#pill_*`) associé à un statut."""
    return {
        DownloadStatus.DOWNLOADING:  "pill_info",
        DownloadStatus.EXTRACTING:   "pill_playlist",
        DownloadStatus.MERGING:      "pill_playlist",
        DownloadStatus.COMPLETED:    "pill_success",
        DownloadStatus.PAUSED:       "pill_warning",
        DownloadStatus.FAILED:       "pill_error",
    }.get(status, "pill_idle")


class StatusPill(QLabel):
    """Badge d'état : libellé lisible + couleur sémantique (aucun style en ligne)."""

    def __init__(self, status: DownloadStatus = DownloadStatus.QUEUED, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(20)
        self.set_status(status)

    def set_status(self, status: DownloadStatus) -> None:
        name = status_pill_name(status)
        if self.objectName() != name:
            self.setObjectName(name)
            self.style().unpolish(self)
            self.style().polish(self)
        self.setText(status.display_name())
        self.setToolTip(f"État : {status.display_name()}")


class Chip(QLabel):
    """Petit jeton neutre (plateforme, type, catégorie)."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setObjectName("chip")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(18)
        font = self.font()
        font.setPixelSize(FONT_MICRO)
        font.setBold(True)
        self.setFont(font)
