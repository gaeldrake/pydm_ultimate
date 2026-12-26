"""Écran YouTube — analyse des liens puis téléchargement via le gestionnaire.

Deux colonnes : à gauche la file d'analyse (URLs, playlist, tableau des liens),
à droite les options (type, qualité, format, sous-titres…) et les
téléchargements en cours. Les options se recalculent selon le type choisi.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QFileDialog, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QScrollArea, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from constants import (AUDIO_FORMATS, AUDIO_QUALITIES, VIDEO_FORMATS,
                       VIDEO_QUALITIES)
from managers.link_queue import link_queue
from models import DownloadType, LinkStatus
from services.youtube_utils import parse_timecode, validate_playlist_items
from ui.card_list import CardList
from theme import HEIGHT, LAYOUT, SPACE, T
from ui.components import (ActionRow, DropZone, EmptyState, PageHeader, PathField,
                           SelectField, TwoColumns, UrlBar, button, form_layout,
                           section_label)
from utils import extract_urls, format_duration, fmt_views

_VIDEO_QUALITIES = VIDEO_QUALITIES      # source unique : constants.py
_VIDEO_FORMATS = VIDEO_FORMATS
_AUDIO_FORMATS = AUDIO_FORMATS
_AUDIO_QUALITIES = AUDIO_QUALITIES
_LOSSLESS = {"FLAC", "WAV"}
_STATUS = {LinkStatus.PENDING: "En attente", LinkStatus.PROCESSING: "Analyse…",
           LinkStatus.AVAILABLE: "Prêt", LinkStatus.FAILED: "Échec"}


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
        self.setObjectName("page")
        page = QVBoxLayout(self)
        page.setContentsMargins(LAYOUT["page"], SPACE["lg"] + SPACE["xs"], LAYOUT["page"], SPACE["lg"])
        page.setSpacing(SPACE['md'])

        head = PageHeader(
            "YouTube",
            "Vidéos, Shorts, playlists et chaînes — les liens sont analysés avant "
            "le téléchargement.", icon_name="play")
        page.addWidget(head)


        # ── Colonne gauche : saisie + file d'analyse ───────────────
        left = QFrame()
        left.setObjectName("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"])
        ll.setSpacing(SPACE['sm'] + 2)

        ll.addWidget(section_label("Liens à analyser"))
        row = QHBoxLayout()
        row.setSpacing(SPACE['sm'])
        self.url_input = UrlBar("https://www.youtube.com/watch?v=…")
        self.url_input.setMinimumHeight(HEIGHT["control"] - 2)
        self.url_input.returnPressed.connect(self._add_url)
        row.addWidget(self.url_input, 1)
        row.addWidget(button("Ajouter", "primary", self._add_url, icon_name="plus"))
        row.addWidget(button("Coller", "secondary", self._paste,
                             tip="Ajouter les URLs du presse-papiers", icon_name="copy"))
        ll.addLayout(row)

        dz = DropZone(text="Glissez-déposez des liens YouTube ici")
        dz.setFixedHeight(HEIGHT["row"])
        dz.urls_dropped.connect(self._add_urls)
        ll.addWidget(dz)

        self.bulk_area = QTextEdit()
        self.bulk_area.setPlaceholderText("Ou collez plusieurs URLs ici (une par ligne)…")
        self.bulk_area.setFixedHeight(HEIGHT["topbar"])
        self.bulk_area.setAcceptRichText(False)
        ll.addWidget(self.bulk_area)
        bulk_row = QHBoxLayout()
        bulk_row.setSpacing(SPACE['sm'])
        bulk_hint = QLabel("Une URL par ligne")
        bulk_hint.setObjectName("hint")
        bulk_row.addWidget(bulk_hint)
        bulk_row.addStretch(1)
        bulk_row.addWidget(button("Ajouter toutes les URLs", "secondary", self._add_bulk,
                                  icon_name="list", compact=True))
        ll.addLayout(bulk_row)

        self.link_table = QTableWidget(0, 6)
        self.link_table.setHorizontalHeaderLabels(
            ["", "Titre", "Durée", "Vues", "Statut", ""])
        hh = self.link_table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (0, 2, 3, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.link_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.link_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.link_table.setAlternatingRowColors(False)
        self.link_table.verticalHeader().setVisible(False)
        self.link_table.verticalHeader().setDefaultSectionSize(HEIGHT["row"])
        self.link_table.setShowGrid(False)
        self.link_table.itemChanged.connect(self._on_item_changed)
        self.link_table.cellClicked.connect(self._cell_clicked)
        ll.addWidget(self.link_table, 1)
        self.link_empty = EmptyState(
            "play", "Aucun lien analysé",
            "Collez une URL YouTube ci-dessus : le titre, la durée et les vues "
            "apparaissent ici avant le téléchargement.")
        self.link_empty.setVisible(False)
        ll.addWidget(self.link_empty, 1)

        self.actions_links = ActionRow([
            button("Tout", "ghost", lambda: self._select_all(True),
                   tip="Tout cocher", icon_name="check"),
            button("Rien", "ghost", lambda: self._select_all(False),
                   tip="Tout décocher", icon_name="x"),
            button("Réessayer", "ghost", link_queue.retry_all_failed,
                   tip="Relancer l'analyse des liens en échec", icon_name="refresh"),
            button("Retirer", "ghost", self._remove_selected,
                   tip="Retirer les lignes sélectionnées", icon_name="trash"),
            button("Vider", "ghost", link_queue.clear_all,
                   tip="Vider la file d'analyse", icon_name="trash"),
        ])
        self.link_stats_lbl = QLabel()
        self.link_stats_lbl.setObjectName("label_meta")
        self.link_stats_row = QHBoxLayout()
        self.link_stats_row.setContentsMargins(0, 0, 0, 0)
        self.link_stats_row.setSpacing(SPACE["sm"])
        self.link_stats_row.addWidget(self.actions_links, 1)
        self.link_stats_row.addWidget(self.link_stats_lbl, 0,
                                      Qt.AlignmentFlag.AlignRight)
        ll.addLayout(self.link_stats_row)


        # ── Colonne droite : options + téléchargements en cours ────
        right = QFrame()
        right.setObjectName("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"])
        rl.setSpacing(SPACE['sm'] + 2)

        rl.addWidget(section_label("Options de téléchargement"))
        form = form_layout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.type_combo = SelectField(width=150, items=["Vidéo", "Audio seulement"])
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        form.addRow("Type", self.type_combo)
        self.quality_combo = SelectField(width=170, items=_VIDEO_QUALITIES)
        self.quality_combo.currentIndexChanged.connect(self._persist)
        form.addRow("Qualité vidéo", self.quality_combo)
        self.audio_q_combo = SelectField(width=150, items=_AUDIO_QUALITIES)
        self.audio_q_combo.currentIndexChanged.connect(self._persist)
        form.addRow("Qualité audio", self.audio_q_combo)
        self.format_combo = SelectField(width=120)
        self.format_combo.currentIndexChanged.connect(self._on_format_changed)
        form.addRow("Format", self.format_combo)

        self.save_path_input = QLineEdit()
        self._save_field = PathField(on_browse=self._browse_save,
                                     placeholder="Dossier par défaut")
        self.save_path_input = self._save_field.line
        form.addRow("Dossier", self._save_field)

        self.playlist_items = QLineEdit()
        self.playlist_items.setPlaceholderText("ex : 1-3,5 (vide = tout)")
        form.addRow("Playlist", self.playlist_items)
        clip = QHBoxLayout()
        clip.setSpacing(SPACE['sm'])
        self.clip_start = QLineEdit()
        self.clip_start.setPlaceholderText("début 0:30")
        self.clip_end = QLineEdit()
        self.clip_end.setPlaceholderText("fin 1:45")
        clip.addWidget(self.clip_start)
        clip.addWidget(self.clip_end)
        cw = QWidget()
        cw.setLayout(clip)
        clip.setContentsMargins(0, 0, 0, 0)
        form.addRow("Extrait", cw)

        self.sponsor_chk = QCheckBox("Supprimer les sponsors (SponsorBlock)")
        self.thumb_chk = QCheckBox("Intégrer la miniature")
        self.subs_chk = QCheckBox("Télécharger les sous-titres (.srt)")
        self.sub_lang = SelectField(width=110)
        self.sub_lang.setEditable(True)
        self.sub_lang.addItems(["en", "fr", "es", "de", "it", "pt", "ar", "ja", "ko",
                                "ru", "zh"])
        self.pl_folder_chk = QCheckBox("Un dossier par playlist")
        for w in (self.sponsor_chk, self.thumb_chk, self.subs_chk, self.pl_folder_chk):
            w.toggled.connect(self._on_toggle)
            form.addRow(w)
        self.sub_lang.currentTextChanged.connect(self._persist)
        form.addRow("Sous-titres", self.sub_lang)
        rl.addLayout(form)

        self.dl_btn = button("Télécharger la sélection", "primary",
                             self._download_selected, icon_name="download",
                             tip="Lancer le téléchargement des liens cochés")
        self.dl_btn.setMinimumHeight(HEIGHT["control"] - 2)
        rl.addWidget(self.dl_btn)

        rl.addWidget(section_label("En cours"))
        self.cards = CardList(
            self.manager,
            lambda i: i.download_type == DownloadType.VIDEO and i.status.name != "COMPLETED"
            and (i.platform == "youtube" or i.options.get("origin") == "youtube"),
            "Aucun téléchargement YouTube en cours.\nLes terminés sont dans "
            "« Téléchargements » et « Historique ».")
        self.cards.message.connect(self.link_stats_lbl.setText)
        rl.addWidget(self.cards, 1)

        columns = TwoColumns(left, right, stretch=(7, 5))
        scroll = QScrollArea()
        scroll.setObjectName("page")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(columns)
        page.addWidget(scroll, 1)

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
                title = f"{title}  —  playlist de {l.playlist_count} vidéos"
            ti = QTableWidgetItem(title)
            ti.setData(Qt.ItemDataRole.UserRole, l.video_id)
            ti.setToolTip(f"{l.url}\n{l.channel}" if l.channel else l.url)
            t.setItem(r, 1, ti)
            t.setItem(r, 2, QTableWidgetItem(format_duration(l.duration) if l.duration else "—"))
            t.setItem(r, 3, QTableWidgetItem(fmt_views(l.views) if l.views else "—"))
            st = QTableWidgetItem(_STATUS.get(l.status, "?"))
            st.setForeground(QColor({
                LinkStatus.PENDING: T("text2"), LinkStatus.PROCESSING: T("info"),
                LinkStatus.AVAILABLE: T("success"), LinkStatus.FAILED: T("error"),
            }.get(l.status, T("text2"))))
            if l.status == LinkStatus.FAILED and l.error:
                st.setToolTip(l.error)
                st.setText("Échec — voir le détail")
            t.setItem(r, 4, st)
            rm = QTableWidgetItem("✕")
            rm.setToolTip("Retirer ce lien")
            t.setItem(r, 5, rm)
        self._filling = False
        self.link_table.setVisible(bool(links))
        self.link_empty.setVisible(not links)
        c = link_queue.counts()
        self.link_stats_lbl.setText(f"{c['available']} prêtes · {c['pending']} en attente")
        self.link_stats_lbl.setToolTip(f"{c['available']} liens prêts, {c['pending']} en "
                                       f"attente d'analyse, {c['failed']} en échec")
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
