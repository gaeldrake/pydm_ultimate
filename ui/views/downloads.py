"""Écran Téléchargements — l'action principale de l'application.

Structure : en-tête (titre + recherche/filtre) → bloc d'action (« hero » :
barre d'URL pleine largeur, qualité, coller) → barre d'actions secondaires →
zone de dépôt discrète → liste de cartes → pied de page (état + statistiques).

Cartes gérées de façon incrémentale (aucune reconstruction complète) ; la
logique métier reste dans `DownloadManager`.
"""

import os
import time
from typing import Dict, List

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QScrollArea,
    QVBoxLayout, QWidget,
)

from constants import VIDEO_QUALITIES
from models import DownloadStatus
from ui.components import (ActionRow, DownloadCard, DropZone, EmptyState, KpiTile, PageHeader,
                           SearchField, SelectField, UrlBar, button, icon_button,
                           kpi_row)
from ui.components.dropzone import urls_from_mime
from ui.widgets import open_item_file, open_item_folder
from utils import detect_category, detect_filename, detect_platform, extract_urls, format_speed, is_valid_url
from theme import HEIGHT, LAYOUT, SPACE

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
    # (type, message) → notification non bloquante gérée par la fenêtre.
    notify = Signal(str, str)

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
        self.setObjectName("page")
        self.setAcceptDrops(True)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)

        # ── En-tête : titre + recherche + filtre ─────────────────────
        head_wrap = QWidget()
        head = QVBoxLayout(head_wrap)
        head.setContentsMargins(LAYOUT["page"], SPACE["lg"] + SPACE["xs"], LAYOUT["page"], SPACE["md"])
        head.setSpacing(0)
        self.header = PageHeader("Téléchargements", "", icon_name="download")
        self.search = SearchField("Rechercher un fichier ou une URL…", width=210)
        self.search.textChanged.connect(self._apply_filter)
        self.filter_combo = SelectField(width=150)
        for label, _ in _FILTERS:
            self.filter_combo.addItem(label)
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        self.header.add_action(self.search)
        self.header.add_action(self.filter_combo)
        head.addWidget(self.header)
        page.addWidget(head_wrap)

        # ── Action principale : une seule zone, pleine largeur ──────
        hero = QFrame()
        hero.setObjectName("hero")
        hv = QVBoxLayout(hero)
        hv.setContentsMargins(LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"])
        hv.setSpacing(SPACE['sm'])

        row = QHBoxLayout()
        row.setSpacing(SPACE['sm'])
        self.url_input = UrlBar()
        self.url_input.returnPressed.connect(self._add_from_input)
        self.url_input.textChanged.connect(self._on_url_changed)
        row.addWidget(self.url_input, 1)
        self.add_btn = button("Ajouter", "primary", self._add_from_input,
                              tip="Ajouter à la file (Ctrl+N)", icon_name="plus")
        self.add_btn.setShortcut(QKeySequence("Ctrl+N"))
        row.addWidget(self.add_btn)
        self.paste_btn = button("Coller", "secondary", self._paste_url,
                                tip="Ajouter l'URL du presse-papiers",
                                icon_name="copy")
        row.addWidget(self.paste_btn)
        hv.addLayout(row)

        opts = QHBoxLayout()
        opts.setSpacing(SPACE['sm'])
        self.quality_combo = SelectField(width=210)
        for label, _ in _QUALITY:
            self.quality_combo.addItem(label)
        self.quality_combo.setToolTip("Qualité vidéo demandée (ignorée pour un fichier direct)")
        opts.addWidget(self.quality_combo)
        self.quality_hint = QLabel("La qualité s'applique aux vidéos et aux pages web.")
        self.quality_hint.setObjectName("hint")
        opts.addWidget(self.quality_hint, 1)
        hv.addLayout(opts)

        hero_wrap = QWidget()
        hw = QHBoxLayout(hero_wrap)
        hw.setContentsMargins(LAYOUT["page"], 0, LAYOUT["page"], SPACE["md"])
        hw.addWidget(hero)
        page.addWidget(hero_wrap)

        # ── Actions secondaires ─────────────────────────────────────
        ctrl = QFrame()
        ctrl.setObjectName("toolbar")
        cl = QHBoxLayout(ctrl)
        cl.setContentsMargins(LAYOUT["page"], SPACE["xs"], LAYOUT["page"],
                              SPACE["xs"])
        cl.setSpacing(0)
        self.toolbar_actions = ActionRow([
            button("Reprendre tout", "secondary", self.manager.resume_all,
                   tip="Reprendre tous les téléchargements en pause",
                   icon_name="play"),
            button("Pause tout", "secondary", self.manager.pause_all,
                   tip="Mettre tous les téléchargements en pause",
                   icon_name="pause"),
            button("Réessayer", "secondary", self.manager.retry_failed,
                   tip="Relancer les téléchargements échoués",
                   icon_name="refresh"),
            button("Nettoyer", "ghost", self.manager.clear_completed,
                   tip="Retirer les téléchargements terminés (fichiers conservés)",
                   icon_name="trash"),
            button("Export CSV", "ghost", self._export_csv,
                   tip="Exporter l'historique complet en CSV",
                   icon_name="list"),
        ])
        self.toolbar_actions.add_stretch()
        cl.addWidget(self.toolbar_actions, 1)
        cl.addSpacing(SPACE["sm"])
        cl.addWidget(icon_button("folder", self._open_download_dir,
                                 tip="Ouvrir le dossier de téléchargement"),
                     0, Qt.AlignmentFlag.AlignTop)
        page.addWidget(ctrl)

        # ── Chiffres clés (grille 4 colonnes → 2 quand la fenêtre rétrécit)
        kpi_wrap = QWidget()
        kw = QVBoxLayout(kpi_wrap)
        kw.setContentsMargins(LAYOUT["page"], SPACE["md"], LAYOUT["page"], 0)
        kw.setSpacing(0)
        self.kpi_active = KpiTile("En cours", "0", "téléchargements actifs")
        self.kpi_queued = KpiTile("En attente", "0", "dans la file")
        self.kpi_done = KpiTile("Terminés", "0", "fichiers prêts")
        self.kpi_speed = KpiTile("Vitesse totale", "0 B/s", "débit cumulé")
        self.kpi_grid = kpi_row(self.kpi_active, self.kpi_queued,
                                self.kpi_done, self.kpi_speed)
        kw.addWidget(self.kpi_grid)
        page.addWidget(kpi_wrap)

        # ── Liste ───────────────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_widget = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_widget)
        self.cards_layout.setContentsMargins(LAYOUT["page"], SPACE["md"],
                                        LAYOUT["page"], SPACE["md"])
        self.cards_layout.setSpacing(SPACE['sm'])
        self.empty_lbl = EmptyState(
            "download", "Aucun téléchargement",
            "Collez une URL ci-dessus, glissez un fichier ici ou reprenez le "
            "presse-papiers.", "Coller le presse-papiers", self._paste_url)
        self._drop_zone = DropZone(text="Glissez-déposez vos liens ici")
        self._drop_zone.setFixedHeight(HEIGHT["row"])
        self._drop_zone.urls_dropped.connect(self.add_urls)
        self.cards_layout.addWidget(self._drop_zone)
        self.cards_layout.addWidget(self.empty_lbl)
        self.cards_layout.addStretch(1)
        scroll.setWidget(self.cards_widget)
        page.addWidget(scroll, 1)

        # ── Pied de page : état local + statistiques ────────────────
        footer = QFrame()
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(24, 4, 24, 4)
        self.status_bar = QLabel("Prêt")
        self.status_bar.setObjectName("label_meta")
        fl.addWidget(self.status_bar, 1)
        self.stats_lbl = QLabel()
        self.stats_lbl.setObjectName("label_meta")
        fl.addWidget(self.stats_lbl)
        footer.setFixedHeight(26)
        page.addWidget(footer)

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
        if hasattr(self, "quality_hint"):
            self.quality_hint.setText(
                "Qualité appliquée à cette vidéo / page web."
                if wants_video else
                "Fichier direct : la qualité est ignorée, le fichier est copié tel quel.")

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
            parts.append(f"{added} ajouté(s)")
            self.notify.emit("success", f"{added} téléchargement(s) ajouté(s) à la file")
        if dup:
            parts.append(f"{dup} déjà dans la liste")
            self.notify.emit("info", f"{dup} URL déjà présente(s) dans la liste")
        if not parts:
            self.status_bar.setText("Aucune URL valide")
            self.notify.emit("warning", "Aucune URL valide reconnue dans le texte collé")
        else:
            self.status_bar.setText(" — ".join(parts))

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
        self.status_bar.setText(f"Exporté : {fp}" if ok else "Export impossible")
        self.notify.emit("success" if ok else "error",
                         f"Historique exporté vers {os.path.basename(fp)}" if ok
                         else "Export CSV impossible (fichier protégé ?)")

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
        # Quand rien n'est listé, l'état vide porte déjà le message de dépôt :
        # on masque la bande dédiée pour ne pas répéter l'affordance.
        self._drop_zone.setVisible(shown > 0)
        if not self._cards:
            self.empty_lbl.title_lbl.setText("Aucun téléchargement")
            self.empty_lbl.setText(
                "Collez une URL ci-dessus, glissez un fichier ici ou reprenez "
                "le presse-papiers.")
            if self.empty_lbl.action_btn:
                self.empty_lbl.action_btn.setVisible(True)
        else:
            self.empty_lbl.title_lbl.setText("Aucun résultat")
            self.empty_lbl.setText("Aucun téléchargement ne correspond à ce filtre "
                                   "ou à cette recherche. Essayez « Tous ».")
            if self.empty_lbl.action_btn:
                self.empty_lbl.action_btn.setVisible(False)

    def _tick(self):
        now = time.time()
        for did, card in self._cards.items():
            it = card.item
            if it.is_active or (it.status == DownloadStatus.FAILED and it.next_retry_at > now):
                card.update_display()
        self._update_stats()

    def _update_stats(self):
        s = self.manager.get_statistics()
        self.kpi_active.set_value(str(s['active']))
        self.kpi_queued.set_value(str(s['queued']))
        self.kpi_done.set_value(str(s['completed']))
        self.kpi_speed.set_value(format_speed(s['total_speed']))
        self.kpi_active.set_accent("accent" if s['active'] else "text0")
        self.kpi_queued.set_accent("warning" if s['queued'] else "text0")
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
