"""
PyDM Ultimate v4.2 — Page YouTube Pro
Les téléchargements passent par le DownloadManager (file unique, pause/reprise,
historique, retry, dashboard…). Les options sont dynamiques selon le type choisi.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from constants import (AUDIO_FORMATS, AUDIO_QUALITIES, VIDEO_FORMATS,
                       VIDEO_QUALITIES)
from managers.link_queue import link_queue
from models import DownloadType, LinkStatus
from services.youtube_utils import parse_timecode, validate_playlist_items
from themes import T
from ui.card_list import CardList
from ui.widgets import DropZone, make_btn
from utils import extract_urls, format_duration, fmt_views

_VIDEO_QUALITIES = VIDEO_QUALITIES      # source unique : constants.py
_VIDEO_FORMATS = VIDEO_FORMATS
_AUDIO_FORMATS = AUDIO_FORMATS
_AUDIO_QUALITIES = AUDIO_QUALITIES
_LOSSLESS = {"FLAC", "WAV"}
_STATUS = {LinkStatus.PENDING: "⏳ En attente", LinkStatus.PROCESSING: "🔄 Analyse…",
           LinkStatus.AVAILABLE: "✅ Prêt", LinkStatus.FAILED: "❌ Échec"}


class YouTubePage(QWidget):
    def __init__(self, config, manager, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = manager
        self._filling = False
        self._build_ui()
        self._load_options()
        self._update_option_state()
        link_queue.start_watchdog()
        link_queue.updated.connect(self._refresh_links)
        self._refresh_links()

    # ── Construction ─────────────────────────────────────────────

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)
        title = QLabel("▶ YouTube Downloader Pro")
        title.setObjectName("page_title")
        ll.addWidget(title)
        sub = QLabel("Vidéos, Shorts, playlists, chaînes. Les liens sont analysés avant le téléchargement.")
        sub.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        ll.addWidget(sub)

        row = QHBoxLayout()
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://www.youtube.com/watch?v=…")
        self.url_input.setClearButtonEnabled(True)
        self.url_input.returnPressed.connect(self._add_url)
        row.addWidget(self.url_input)
        row.addWidget(make_btn("➕ Ajouter", "btn_primary", self._add_url))
        row.addWidget(make_btn("📋 Coller", "btn_secondary", self._paste, tip="Ajouter les URLs du presse-papiers"))
        ll.addLayout(row)

        dz = DropZone()
        dz.urls_dropped.connect(self._add_urls)
        ll.addWidget(dz)

        self.bulk_area = QTextEdit()
        self.bulk_area.setPlaceholderText("Ou collez plusieurs URLs ici (une par ligne)…")
        self.bulk_area.setFixedHeight(64)
        self.bulk_area.setAcceptRichText(False)
        ll.addWidget(self.bulk_area)
        ll.addWidget(make_btn("➕ Ajouter toutes les URLs", "btn_secondary", self._add_bulk))

        self.link_table = QTableWidget(0, 6)
        self.link_table.setHorizontalHeaderLabels(["✓", "Titre", "Durée", "Vues", "Statut", ""])
        hh = self.link_table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (0, 2, 3, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.link_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.link_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.link_table.setAlternatingRowColors(True)
        self.link_table.verticalHeader().setVisible(False)
        self.link_table.itemChanged.connect(self._on_item_changed)
        self.link_table.cellClicked.connect(self._cell_clicked)
        ll.addWidget(self.link_table, 1)

        ctrl = QHBoxLayout()
        ctrl.addWidget(make_btn("☑ Tout", "btn_secondary", lambda: self._select_all(True), tip="Tout cocher"))
        ctrl.addWidget(make_btn("☐ Rien", "btn_secondary", lambda: self._select_all(False), tip="Tout décocher"))
        ctrl.addWidget(make_btn("🔄 Réessayer", "btn_secondary", link_queue.retry_all_failed, tip="Relancer l'analyse des liens en échec"))
        ctrl.addWidget(make_btn("✕ Retirer", "btn_secondary", self._remove_selected,
                                tip="Retire les lignes sélectionnées du tableau"))
        ctrl.addWidget(make_btn("🗑 Vider", "btn_secondary", link_queue.clear_all))
        ctrl.addStretch()
        self.link_stats_lbl = QLabel()
        self.link_stats_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        ctrl.addWidget(self.link_stats_lbl)
        ll.addLayout(ctrl)
        layout.addWidget(left, 6)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        g = QGroupBox("Options de téléchargement")
        f = QFormLayout(g)
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Vidéo", "Audio seulement"])
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        f.addRow("Type :", self.type_combo)
        self.quality_combo = QComboBox()
        self.quality_combo.addItems(_VIDEO_QUALITIES)
        self.quality_combo.currentIndexChanged.connect(self._persist)
        f.addRow("Qualité vidéo :", self.quality_combo)
        self.audio_q_combo = QComboBox()
        self.audio_q_combo.addItems(_AUDIO_QUALITIES)
        self.audio_q_combo.currentIndexChanged.connect(self._persist)
        f.addRow("Qualité audio :", self.audio_q_combo)
        self.format_combo = QComboBox()
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        f.addRow("Format :", self.format_combo)

        self.save_path_input = QLineEdit()
        self.save_path_input.setPlaceholderText("Dossier par défaut (Paramètres)")
        sp = QHBoxLayout()
        sp.addWidget(self.save_path_input)
        sp.addWidget(make_btn("📂", "btn_secondary", self._browse_save, tip="Choisir un dossier"))
        sw = QWidget(); sw.setLayout(sp); sp.setContentsMargins(0, 0, 0, 0)
        f.addRow("Dossier :", sw)

        self.playlist_items = QLineEdit()
        self.playlist_items.setPlaceholderText("ex : 1-3,5  (vide = toute la playlist)")
        f.addRow("Éléments de playlist :", self.playlist_items)
        clip = QHBoxLayout()
        self.clip_start = QLineEdit(); self.clip_start.setPlaceholderText("début 0:30")
        self.clip_end = QLineEdit(); self.clip_end.setPlaceholderText("fin 1:45")
        clip.addWidget(self.clip_start); clip.addWidget(self.clip_end)
        cw = QWidget(); cw.setLayout(clip); clip.setContentsMargins(0, 0, 0, 0)
        f.addRow("Extrait (optionnel) :", cw)

        self.sponsor_chk = QCheckBox("Supprimer les sponsors (SponsorBlock)")
        self.thumb_chk = QCheckBox("Intégrer la miniature")
        self.subs_chk = QCheckBox("Télécharger les sous-titres (.srt)")
        self.sub_lang = QComboBox()
        self.sub_lang.setEditable(True)
        self.sub_lang.addItems(["en", "fr", "es", "de", "it", "pt", "ar", "ja", "ko", "ru", "zh"])
        self.pl_folder_chk = QCheckBox("Un dossier par playlist")
        for w in (self.sponsor_chk, self.thumb_chk, self.subs_chk, self.pl_folder_chk):
            w.toggled.connect(self._on_toggle)
            f.addRow("", w)
        self.sub_lang.currentTextChanged.connect(self._persist)
        f.addRow("Langue des sous-titres :", self.sub_lang)
        rl.addWidget(g)

        self.dl_btn = make_btn("⬇ Télécharger la sélection", "btn_primary", self._download_selected)
        self.dl_btn.setMinimumHeight(38)
        rl.addWidget(self.dl_btn)

        lbl = QLabel("TÉLÉCHARGEMENTS EN COURS")
        lbl.setObjectName("section_label")
        rl.addWidget(lbl)
        self.cards = CardList(
            self.manager,
            lambda i: i.download_type == DownloadType.VIDEO and i.status.name != "COMPLETED"
            and (i.platform == "youtube" or i.options.get("origin") == "youtube"),
            "Aucun téléchargement YouTube en cours.\nLes terminés sont dans « Téléchargements » et « Historique ».")
        self.cards.message.connect(self.link_stats_lbl.setText)
        rl.addWidget(self.cards, 1)
        layout.addWidget(right, 4)

    # ── Options ──────────────────────────────────────────────────

    def _is_audio(self) -> bool:
        return self.type_combo.currentIndex() == 1

    def _load_options(self):
        c = self.config
        self._filling = True
        self.type_combo.setCurrentIndex(0)
        self._fill_formats()
        i = self.quality_combo.findText(c.get("yt_video_quality", "1080p (Full HD)"))
        self.quality_combo.setCurrentIndex(max(0, i))
        i = self.audio_q_combo.findText(c.get("yt_audio_quality", "320 kbps"))
        self.audio_q_combo.setCurrentIndex(max(0, i))
        self.sponsor_chk.setChecked(bool(c.get("yt_sponsorblock", True)))
        self.thumb_chk.setChecked(bool(c.get("yt_embed_thumbnail", True)))
        self.subs_chk.setChecked(bool(c.get("yt_write_subs", False)))
        self.pl_folder_chk.setChecked(bool(c.get("yt_prefer_playlist_folder", True)))
        self.sub_lang.setCurrentText(str(c.get("yt_sub_lang", "en")))
        self._filling = False

    def _fill_formats(self):
        audio = self._is_audio()
        formats = _AUDIO_FORMATS if audio else _VIDEO_FORMATS
        cur = str(self.config.get("yt_audio_format" if audio else "yt_video_format", formats[0])).upper()
        self.format_combo.blockSignals(True)
        self.format_combo.clear()
        self.format_combo.addItems(formats)
        self.format_combo.setCurrentIndex(max(0, self.format_combo.findText(cur)))
        self.format_combo.blockSignals(False)

    def _on_type_changed(self):
        self._fill_formats()
        self._update_option_state()
        self._persist()

    def _on_format_changed(self):
        self._update_option_state()
        self._persist()

    def _on_toggle(self):
        self._update_option_state()
        self._persist()

    def _update_option_state(self):
        audio = self._is_audio()
        self.quality_combo.setEnabled(not audio)
        self.audio_q_combo.setEnabled(audio and self.format_combo.currentText() not in _LOSSLESS)
        self.subs_chk.setEnabled(not audio)
        self.sub_lang.setEnabled(not audio and self.subs_chk.isChecked())
        self.clip_start.setEnabled(True)
        has_pl = any(l.is_playlist for l in link_queue.get_all())
        self.playlist_items.setEnabled(has_pl)
        self.pl_folder_chk.setEnabled(has_pl)
        self.playlist_items.setToolTip("" if has_pl else "Ajoutez une playlist pour activer ce champ")

    def _persist(self, *_):
        if self._filling:
            return
        audio = self._is_audio()
        upd = {"yt_video_quality": self.quality_combo.currentText(),
               "yt_audio_quality": self.audio_q_combo.currentText(),
               "yt_sponsorblock": self.sponsor_chk.isChecked(),
               "yt_embed_thumbnail": self.thumb_chk.isChecked(),
               "yt_write_subs": self.subs_chk.isChecked(),
               "yt_sub_lang": self.sub_lang.currentText().strip() or "en",
               "yt_prefer_playlist_folder": self.pl_folder_chk.isChecked()}
        if self.format_combo.currentText():
            upd["yt_audio_format" if audio else "yt_video_format"] = self.format_combo.currentText()
        self.config.update(upd)

    def reload_options(self):
        """Réapplique les réglages globaux (après Paramètres / réinitialisation)."""
        self._load_options()
        self._update_option_state()

    def _browse_save(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de sauvegarde",
                                             self.save_path_input.text() or self.config.get("download_directory"))
        if d:
            self.save_path_input.setText(d)

    # ── Liens ────────────────────────────────────────────────────

    def _add_urls(self, urls):
        new = dup = 0
        for u in urls:
            _, created = link_queue.add_ex(u)
            new += created
            dup += (not created)
        self.link_stats_lbl.setText(" — ".join(p for p in (f"{new} ajouté(s)" if new else "", f"{dup} déjà présent(s)" if dup else "") if p) or "Aucune URL valide")

    def _add_url(self):
        text = self.url_input.text().strip()
        if not text:
            return
        urls = extract_urls(text)
        if not urls:
            QMessageBox.warning(self, "URL invalide", "Collez une URL YouTube valide (https://…).")
            return
        self._add_urls(urls)
        self.url_input.clear()

    def _paste(self):
        from PySide6.QtGui import QGuiApplication
        urls = extract_urls(QGuiApplication.clipboard().text())
        self._add_urls(urls) if urls else self.link_stats_lbl.setText("Presse-papiers : aucune URL")

    def _add_bulk(self):
        urls = extract_urls(self.bulk_area.toPlainText())
        if urls:
            self._add_urls(urls)
            self.bulk_area.clear()
        else:
            self.link_stats_lbl.setText("Aucune URL valide dans la zone de texte")

    def _on_item_changed(self, item):
        if self._filling or item.column() != 0:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key:
            link_queue.set_selected(key, item.checkState() == Qt.CheckState.Checked)

    def _cell_clicked(self, row: int, col: int):
        if col == 5:
            it = self.link_table.item(row, 1)
            if it:
                link_queue.remove(it.data(Qt.ItemDataRole.UserRole))

    def _select_all(self, value: bool):
        for l in link_queue.get_all():
            link_queue.set_selected(l.video_id, value)
        self._refresh_links()

    def _remove_selected(self):
        keys = {self.link_table.item(r.row(), 1).data(Qt.ItemDataRole.UserRole)
                for r in self.link_table.selectionModel().selectedRows()}
        if keys:
            link_queue.remove_many(keys)

    def _refresh_links(self):
        links = link_queue.get_all()
        self._filling = True
        t = self.link_table
        t.setRowCount(len(links))
        for r, l in enumerate(links):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk.setCheckState(Qt.CheckState.Checked if l.selected else Qt.CheckState.Unchecked)
            chk.setData(Qt.ItemDataRole.UserRole, l.video_id)
            t.setItem(r, 0, chk)
            title = l.title or l.url
            if l.is_playlist and l.playlist_count:
                title = f"📚 {title}  ({l.playlist_count} vidéos)"
            ti = QTableWidgetItem(title)
            ti.setData(Qt.ItemDataRole.UserRole, l.video_id)
            ti.setToolTip(f"{l.url}\n{l.channel}" if l.channel else l.url)
            t.setItem(r, 1, ti)
            t.setItem(r, 2, QTableWidgetItem(format_duration(l.duration) if l.duration else "—"))
            t.setItem(r, 3, QTableWidgetItem(fmt_views(l.views) if l.views else "—"))
            st = QTableWidgetItem(_STATUS.get(l.status, "?"))
            if l.status == LinkStatus.FAILED:
                st.setToolTip(l.error)
            t.setItem(r, 4, st)
            rm = QTableWidgetItem("✕")
            rm.setToolTip("Retirer ce lien")
            t.setItem(r, 5, rm)
        self._filling = False
        c = link_queue.counts()
        self.link_stats_lbl.setText(f"⏳ {c['pending']} · ✅ {c['available']} · ❌ {c['failed']}")
        self._update_option_state()
        self.dl_btn.setEnabled(c["available"] > 0)

    # ── Téléchargement ───────────────────────────────────────────

    def _download_selected(self):
        links = [l for l in link_queue.get_available() if l.selected]
        if not links:
            QMessageBox.information(self, "Rien à télécharger",
                                    "Aucun lien prêt et coché. Ajoutez une URL puis attendez « ✅ Prêt ».")
            return
        spec = self.playlist_items.text().strip()
        if not validate_playlist_items(spec):
            QMessageBox.warning(self, "Éléments invalides", "Format attendu : 1-3,5,9-11")
            return
        cs, ce = self.clip_start.text().strip(), self.clip_end.text().strip()
        for tc in (cs, ce):
            if tc and parse_timecode(tc) is None:
                QMessageBox.warning(self, "Extrait invalide", f"Durée non reconnue : « {tc} » (format 1:23 ou 0:01:23)")
                return
        if cs and ce and parse_timecode(ce) <= parse_timecode(cs):
            QMessageBox.warning(self, "Extrait invalide", "La fin doit être après le début.")
            return
        audio = self._is_audio()
        save_dir = self.save_path_input.text().strip()
        opts = {
            "format": self.format_combo.currentText() if not audio else "MP4",
            "audio_format": self.format_combo.currentText() if audio else "MP3",
            "audio_quality": self.audio_q_combo.currentText(),
            "subs": self.subs_chk.isChecked() and not audio,
            "sub_lang": self.sub_lang.currentText().strip() or "en",
            "embed_thumb": self.thumb_chk.isChecked(),
            "sponsorblock": self.sponsor_chk.isChecked(),
            "playlist_folder": self.pl_folder_chk.isChecked(),
            "origin": "youtube",
        }
        if cs:
            opts["clip_start"] = cs
        if ce:
            opts["clip_end"] = ce
        started = 0
        for l in links:
            try:
                self.manager.add_download_ex(
                    l.url, quality=self.quality_combo.currentText(), extract_audio=audio,
                    options=dict(opts), is_playlist=l.is_playlist,
                    playlist_items=spec if l.is_playlist else "", save_dir=save_dir,
                    force_video=True)
            except ValueError:
                continue
            link_queue.remove(l.video_id)
            started += 1
        self.link_stats_lbl.setText(f"⬇ {started} téléchargement(s) lancé(s)")
