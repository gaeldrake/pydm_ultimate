"""
PyDM Ultimate v4.2 — Page Téléchargements
Cartes gérées de façon incrémentale (pas de reconstruction complète),
filtre + recherche en direct, ajout multi-URLs, aperçu des doublons.
"""

import os
import time
from typing import Dict, List

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QScrollArea, QVBoxLayout, QWidget,
)

from constants import VIDEO_QUALITIES
from models import DownloadStatus
from themes import T
from ui.widgets import (
    DownloadCard, DropZone, make_btn, open_item_file, open_item_folder,
    urls_from_mime,
)
from utils import detect_category, detect_filename, detect_platform, extract_urls, format_speed, is_valid_url

# Liste commune (constants.py) + l'option audio spécifique à cette page.
_QUALITY = [(label, label) for label in VIDEO_QUALITIES] + [("Audio seulement", "audio_only")]
_FILTERS = [
    ("Tous", None),
    ("Actifs", lambda i: i.is_active),
    ("En attente", lambda i: i.status == DownloadStatus.QUEUED),
    ("Pausés", lambda i: i.status == DownloadStatus.PAUSED),
    ("Terminés", lambda i: i.status == DownloadStatus.COMPLETED),
    ("Échoués", lambda i: i.status == DownloadStatus.FAILED),
]
_VIDEO_PLATFORMS = ("youtube", "facebook", "pinterest", "instagram", "tiktok")


class DownloadsPage(QWidget):
    def __init__(self, manager, config, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.config = config
        self._cards: Dict[str, DownloadCard] = {}
        self._build_ui()
        manager.ui_event.connect(self._on_manager_event)
        self._reconcile()

    # ── Construction ─────────────────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QFrame()
        toolbar.setObjectName("card")
        toolbar.setFixedHeight(60)
        tbl = QHBoxLayout(toolbar)
        tbl.setContentsMargins(16, 8, 16, 8)
        title = QLabel("📥 Téléchargements")
        title.setObjectName("page_title")
        tbl.addWidget(title)
        tbl.addStretch()

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Coller une ou plusieurs URLs…")
        self.url_input.setMinimumWidth(300)
        self.url_input.setClearButtonEnabled(True)
        self.url_input.returnPressed.connect(self._add_from_input)
        self.url_input.textChanged.connect(self._on_url_changed)
        tbl.addWidget(self.url_input)

        self.quality_combo = QComboBox()
        for label, _ in _QUALITY:
            self.quality_combo.addItem(label)
        tbl.addWidget(self.quality_combo)

        self.add_btn = make_btn("➕ Ajouter", "btn_primary", self._add_from_input,
                                tip="Ajouter à la file (Ctrl+N)")
        self.add_btn.setShortcut(QKeySequence("Ctrl+N"))
        tbl.addWidget(self.add_btn)
        tbl.addWidget(make_btn("📋 Coller", "btn_secondary", self._paste_url,
                               tip="Ajouter l'URL du presse-papiers"))
        tbl.addWidget(make_btn("📁", "btn_secondary", self._open_download_dir,
                               tip="Ouvrir le dossier de téléchargement"))
        layout.addWidget(toolbar)

        drop_wrap = QWidget()
        dl = QHBoxLayout(drop_wrap)
        dl.setContentsMargins(16, 6, 16, 0)
        self._drop_zone = DropZone()
        self._drop_zone.urls_dropped.connect(self.add_urls)
        dl.addWidget(self._drop_zone)
        layout.addWidget(drop_wrap)

        ctrl = QWidget()
        ctrl.setFixedHeight(46)
        cl = QHBoxLayout(ctrl)
        cl.setContentsMargins(16, 4, 16, 4)
        cl.setSpacing(8)
        cl.addWidget(make_btn("▶ Reprendre tout", "btn_secondary", self.manager.resume_all,
                              tip="Reprendre tous les téléchargements en pause"))
        cl.addWidget(make_btn("⏸ Pause tout", "btn_secondary", self.manager.pause_all))
        cl.addWidget(make_btn("🔁 Réessayer", "btn_secondary", self.manager.retry_failed))
        cl.addWidget(make_btn("🧹 Nettoyer", "btn_secondary", self.manager.clear_completed,
                              tip="Retire les téléchargements terminés de la liste (fichiers conservés)"))
        cl.addWidget(make_btn("📊 Export CSV", "btn_secondary", self._export_csv))
        cl.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔎 Filtrer…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(180)
        self.search.textChanged.connect(self._apply_filter)
        cl.addWidget(self.search)
        self.filter_combo = QComboBox()
        for label, _ in _FILTERS:
            self.filter_combo.addItem(label)
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        cl.addWidget(self.filter_combo)
        layout.addWidget(ctrl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_widget = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_widget)
        self.cards_layout.setContentsMargins(16, 12, 16, 12)
        self.cards_layout.setSpacing(8)
        self.empty_lbl = QLabel("Aucun téléchargement.\nCollez une URL ci-dessus ou glissez-la dans la zone.")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet(f"color:{T('text3')}; font-size:14px; padding:40px;")
        self.cards_layout.addWidget(self.empty_lbl)
        self.cards_layout.addStretch()
        scroll.setWidget(self.cards_widget)
        layout.addWidget(scroll, 1)

        footer = QFrame()
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(16, 0, 16, 0)
        self.status_bar = QLabel("Prêt")
        self.status_bar.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        fl.addWidget(self.status_bar, 1)
        self.stats_lbl = QLabel()
        self.stats_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        fl.addWidget(self.stats_lbl)
        footer.setFixedHeight(26)
        layout.addWidget(footer)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(500)

    # ── Ajout ────────────────────────────────────────────────────

    def _looks_like_file(self, url: str) -> bool:
        return detect_category(detect_filename(url)) != "Other" or url.lower().startswith(("ftp", "sftp"))

    def _on_url_changed(self, text: str):
        """Qualité : utile seulement pour les vidéos → activée dynamiquement."""
        urls = extract_urls(text)
        if not urls:
            self.quality_combo.setEnabled(True)
            self.quality_combo.setToolTip("")
            return
        wants_video = any(detect_platform(u) in _VIDEO_PLATFORMS or not self._looks_like_file(u)
                          for u in urls)
        self.quality_combo.setEnabled(wants_video)
        self.quality_combo.setToolTip("" if wants_video else
                                      "La qualité ne s'applique qu'aux vidéos/pages web")

    def add_urls(self, urls: List[str]):
        label = self.quality_combo.currentText()
        quality = dict(_QUALITY).get(label, VIDEO_QUALITIES[0])
        audio = quality == "audio_only"
        added = dup = 0
        for url in urls:
            try:
                _, created = self.manager.add_download_ex(
                    url, quality=VIDEO_QUALITIES[0] if audio else quality,
                    extract_audio=audio)
            except ValueError:
                continue
            added += created
            dup += (not created)
        parts = []
        if added:
            parts.append(f"✅ {added} ajouté(s)")
        if dup:
            parts.append(f"ℹ {dup} déjà dans la liste")
        self.status_bar.setText(" — ".join(parts) or "Aucune URL valide")

    def _add_from_input(self):
        text = self.url_input.text().strip()
        if not text:
            return
        urls = extract_urls(text) or ([text] if is_valid_url(text) else [])
        if not urls:
            QMessageBox.warning(self, "URL invalide", f"URL non reconnue :\n{text}")
            return
        self.add_urls(urls)
        self.url_input.clear()

    def _paste_url(self):
        urls = extract_urls(QGuiApplication.clipboard().text())
        if urls:
            self.add_urls(urls)
        else:
            self.status_bar.setText("Le presse-papiers ne contient aucune URL valide")

    def _open_download_dir(self):
        d = self.config.get("download_directory")
        os.makedirs(d, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _export_csv(self):
        fp, _ = QFileDialog.getSaveFileName(self, "Exporter l'historique", "pydm_historique.csv", "CSV (*.csv)")
        if not fp:
            return
        if not fp.lower().endswith(".csv"):
            fp += ".csv"
        ok = self.manager.export_history_csv(fp)
        self.status_bar.setText(f"✅ Exporté : {fp}" if ok else "❌ Export impossible")

    # ── Événements du manager (thread UI) ────────────────────────

    def _on_manager_event(self, event: str, data):
        if event == "added":
            item = self.manager.get_download(data)
            if item and data not in self._cards:
                self._add_card(item)
        elif event == "removed":
            self._remove_card(data)
        elif event == "refresh":
            self._reconcile()
        elif event in ("status", "progress", "completed"):
            card = self._cards.get(data)
            item = self.manager.get_download(data)
            if card and item:
                card.item = item
                card.update_display()
                if event != "progress":
                    self._apply_filter()
            elif item and not card:
                self._add_card(item)
        elif event == "duplicate":
            self.status_bar.setText("ℹ Déjà dans la liste")
        self._update_stats()

    def _add_card(self, item):
        card = DownloadCard(item)
        card.pause_requested.connect(self.manager.pause_download)
        card.resume_requested.connect(self.manager.resume_download)
        card.remove_requested.connect(self._remove_clicked)
        card.delete_file_requested.connect(self._delete_file_clicked)
        card.open_folder_requested.connect(self._open_folder)
        card.open_file_requested.connect(self._open_file)
        self.cards_layout.insertWidget(1, card)        # 0 = message « vide »
        self._cards[item.id] = card
        self._apply_filter()

    def _remove_card(self, did: str):
        card = self._cards.pop(did, None)
        if card:
            self.cards_layout.removeWidget(card)
            card.deleteLater()
        self._apply_filter()

    def _reconcile(self):
        """Aligne les cartes sur manager.downloads (ajouts/suppressions seulement)."""
        with self.manager._lock:
            items = list(self.manager.downloads)
        wanted = {i.id for i in items}
        for did in [d for d in self._cards if d not in wanted]:
            self._remove_card(did)
        for item in items:                              # ancien → récent : le récent finit en haut
            if item.id not in self._cards:
                self._add_card(item)
        self._apply_filter()
        self._update_stats()

    # ── Actions des cartes ───────────────────────────────────────

    def _remove_clicked(self, did: str):
        item = self.manager.get_download(did)
        if not item:
            return
        if item.status != DownloadStatus.COMPLETED:
            r = QMessageBox.question(
                self, "Retirer le téléchargement",
                f"Retirer « {item.filename} » ?\nLes données partielles seront supprimées.")
            if r != QMessageBox.StandardButton.Yes:
                return
        self.manager.remove_download(did)

    def _delete_file_clicked(self, did: str):
        item = self.manager.get_download(did)
        if not item:
            return
        r = QMessageBox.question(
            self, "Supprimer le fichier",
            f"Supprimer définitivement « {item.filename} » du disque ?")
        if r == QMessageBox.StandardButton.Yes:
            self.manager.remove_download(did, delete_file=True)

    def _open_folder(self, did: str):
        item = self.manager.get_download(did)
        if item and not open_item_folder(item):
            self.status_bar.setText("Dossier introuvable")

    def _open_file(self, did: str):
        item = self.manager.get_download(did)
        if item and not open_item_file(item):
            self.status_bar.setText("Fichier introuvable (déplacé ou supprimé ?)")

    # ── Filtre / stats / horloge ─────────────────────────────────

    def _apply_filter(self, *_):
        pred = _FILTERS[self.filter_combo.currentIndex()][1]
        q = self.search.text().strip().lower()
        shown = 0
        for did, card in self._cards.items():
            it = card.item
            ok = (pred is None or pred(it)) and (
                not q or q in (it.filename or "").lower() or q in it.url.lower())
            card.setVisible(ok)
            shown += ok
        self.empty_lbl.setVisible(shown == 0)
        self.empty_lbl.setText(
            "Aucun téléchargement.\nCollez une URL ci-dessus ou glissez-la dans la zone."
            if not self._cards else "Aucun résultat pour ce filtre.")

    def _tick(self):
        now = time.time()
        for did, card in self._cards.items():
            it = card.item
            if it.is_active or (it.status == DownloadStatus.FAILED and it.next_retry_at > now):
                card.update_display()
        self._update_stats()

    def _update_stats(self):
        s = self.manager.get_statistics()
        self.stats_lbl.setText(
            f"Total {s['total']} · Actifs {s['active']} · En attente {s['queued']} · "
            f"Terminés {s['completed']} · ⚡ {format_speed(s['total_speed'])}")

    # ── Drag & drop sur toute la page ────────────────────────────

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = urls_from_mime(e.mimeData())
        if urls:
            self.add_urls(urls)
        e.acceptProposedAction()
