"""
PyDM Ultimate v4.2 — Liste de cartes filtrée sur le DownloadManager
(utilisée par les pages YouTube et Réseaux sociaux)
"""

import time
from typing import Callable, Dict

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QLabel, QMessageBox, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from models import DownloadStatus
from ui.widgets import DownloadCard, open_item_file, open_item_folder
from theme import SPACE


class CardList(QScrollArea):
    message = Signal(str)

    def __init__(self, manager, predicate: Callable, empty_text: str = "Aucun téléchargement", parent=None):
        super().__init__(parent)
        self.manager = manager
        self.predicate = predicate
        self._cards: Dict[str, DownloadCard] = {}
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self._lay = QVBoxLayout(body)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(SPACE['sm'])
        self._empty = QLabel(empty_text)
        self._empty.setObjectName("empty_hint")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        self._empty.setContentsMargins(24, 24, 24, 24)
        self._empty.setMinimumHeight(120)
        self._empty.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._lay.addWidget(self._empty, 1)
        self._lay.addStretch()
        self.setWidget(body)
        manager.ui_event.connect(self._on_event)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(500)
        self.reconcile()

    # ── Gestion incrémentale ─────────────────────────────────────

    def count(self) -> int:
        return len(self._cards)

    def reconcile(self):
        with self.manager._lock:
            items = [i for i in self.manager.downloads if self.predicate(i)]
        wanted = {i.id for i in items}
        for did in [d for d in self._cards if d not in wanted]:
            self._drop(did)
        for it in items:
            if it.id not in self._cards:
                self._add(it)
        self._empty.setVisible(not self._cards)

    def _add(self, item):
        c = DownloadCard(item)
        c.pause_requested.connect(self.manager.pause_download)
        c.resume_requested.connect(self.manager.resume_download)
        c.remove_requested.connect(self._remove)
        c.delete_file_requested.connect(self._delete_file)
        c.open_folder_requested.connect(self._open_folder)
        c.open_file_requested.connect(self._open_file)
        self._lay.insertWidget(1, c)
        self._cards[item.id] = c

    def _drop(self, did):
        c = self._cards.pop(did, None)
        if c:
            self._lay.removeWidget(c)
            c.deleteLater()

    def _on_event(self, event, data):
        if event in ("refresh", "removed", "added"):
            self.reconcile()
            return
        if event in ("status", "progress", "completed"):
            item = self.manager.get_download(data)
            if not item:
                return
            card = self._cards.get(data)
            if card:
                if self.predicate(item):
                    card.item = item
                    card.update_display()
                else:
                    self._drop(data)
                    self._empty.setVisible(not self._cards)
            elif self.predicate(item):
                self._add(item)
                self._empty.setVisible(False)

    def _tick(self):
        now = time.time()
        for card in self._cards.values():
            it = card.item
            if it.is_active or (it.status == DownloadStatus.FAILED and it.next_retry_at > now):
                card.update_display()

    # ── Actions ──────────────────────────────────────────────────

    def _remove(self, did):
        item = self.manager.get_download(did)
        if not item:
            return
        if item.status != DownloadStatus.COMPLETED:
            r = QMessageBox.question(self, "Retirer", f"Retirer « {item.filename} » ?\nLes données partielles seront supprimées.")
            if r != QMessageBox.StandardButton.Yes:
                return
        self.manager.remove_download(did)

    def _delete_file(self, did):
        item = self.manager.get_download(did)
        if item and QMessageBox.question(self, "Supprimer le fichier",
                                         f"Supprimer « {item.filename} » du disque ?") == QMessageBox.StandardButton.Yes:
            self.manager.remove_download(did, delete_file=True)

    def _open_folder(self, did):
        item = self.manager.get_download(did)
        if item and not open_item_folder(item):
            self.message.emit("Dossier introuvable")

    def _open_file(self, did):
        item = self.manager.get_download(did)
        if item and not open_item_file(item):
            self.message.emit("Fichier introuvable")
