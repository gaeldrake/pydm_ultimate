"""Écran Réseaux sociaux (Pinterest, Instagram, Facebook, TikTok).

Un onglet par plateforme, un panneau par étape (URL → options → action), puis la
liste des téléchargements en cours. Tout passe par `DownloadManager`.
"""

import threading

import yt_dlp
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMessageBox, QTabWidget, QVBoxLayout, QWidget,
)

from constants import VIDEO_QUALITIES
from models import DownloadType
from theme import HEIGHT, LAYOUT, SPACE, T, icon
from ui.card_list import CardList
from ui.components import (DropZone, PageHeader, PathField, SelectField, UrlBar,
                           button, form_layout, section_label)
from utils import detect_platform, extract_urls, format_duration, friendly_error

_QUALITY = [(label, label) for label in VIDEO_QUALITIES]
_SOCIAL = ("pinterest", "instagram", "facebook", "tiktok")


class SocialMediaPage(QWidget):
    PLATFORMS = {
        "Pinterest": {"icon": "link",  "key": "pinterest_output_dir"},
        "Instagram": {"icon": "window", "key": "ig_output_dir"},
        "Facebook":  {"icon": "globe", "key": "fb_output_dir"},
        "TikTok":    {"icon": "music", "key": "tiktok_output_dir"},
    }
    _info_ready = Signal(str, str)       # plateforme, texte (thread → UI)

    def __init__(self, config, manager, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = manager
        self._tabs = {}                  # nom → dict de widgets
        self._build_ui()
        self._info_ready.connect(self._set_info)

    # ── Construction ─────────────────────────────────────────────

    def _build_ui(self):
        self.setObjectName("page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(LAYOUT["page"], SPACE["lg"] + SPACE["xs"], LAYOUT["page"], SPACE["lg"])
        layout.setSpacing(SPACE['md'])

        layout.addWidget(PageHeader(
            "Réseaux sociaux",
            "Pinterest · Instagram · Facebook · TikTok — propulsé par yt-dlp",
            icon_name="globe"))

        self.tabs = QTabWidget()
        for name, info in self.PLATFORMS.items():
            self.tabs.addTab(self._build_tab(name), name)
            self.tabs.setTabIcon(self.tabs.count() - 1,
                                 icon(info["icon"], T("text2"), 16))
        layout.addWidget(self.tabs, 3)

        head = QHBoxLayout()
        head.addWidget(section_label("Téléchargements"))
        head.addStretch(1)
        self.status_lbl = QLabel()
        self.status_lbl.setObjectName("label_meta")
        head.addWidget(self.status_lbl)
        layout.addLayout(head)

        self.cards = CardList(
            self.manager,
            lambda i: i.download_type == DownloadType.VIDEO and (
                i.platform in _SOCIAL or i.options.get("origin") == "social"),
            "Aucun téléchargement de réseau social pour l'instant.")
        cards_panel = QFrame()
        cards_panel.setObjectName("panel")
        cp = QVBoxLayout(cards_panel)
        cp.setContentsMargins(SPACE["md"], SPACE["md"], SPACE["md"], SPACE["md"])
        cp.setSpacing(0)
        cp.addWidget(self.cards, 1)
        layout.addWidget(cards_panel, 4)
        self.cards.message.connect(self.status_lbl.setText)

        ctrl = QHBoxLayout()
        ctrl.addWidget(button("Retirer les terminés", "ghost", self._clear_completed,
                              icon_name="trash",
                              tip="Retire de cette liste les téléchargements terminés"))
        ctrl.addStretch(1)
        layout.addLayout(ctrl)

    def _build_tab(self, name: str) -> QWidget:
        info = self.PLATFORMS[name]
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(SPACE['md'])
        ui = {}

        panel = QFrame()
        panel.setObjectName("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"])
        pl.setSpacing(SPACE['sm'] + 2)

        row = QHBoxLayout()
        row.setSpacing(SPACE['sm'])
        ui["url"] = UrlBar(f"URL {name}…")
        ui["url"].setMinimumHeight(HEIGHT["control"] - 2)
        ui["url"].returnPressed.connect(lambda n=name: self._download(n))
        row.addWidget(ui["url"], 1)
        row.addWidget(button("Analyser", "secondary", lambda _=False, n=name: self._analyze(n),
                             tip="Affiche le titre, la durée et l'auteur",
                             icon_name="search"))
        pl.addLayout(row)

        dz = DropZone(text=f"Glissez une URL {name} ici")
        dz.setFixedHeight(HEIGHT["row"])
        dz.urls_dropped.connect(lambda urls, n=name: self._dropped(n, urls))
        pl.addWidget(dz)

        ui["info"] = QLabel(f"Collez une URL {name} puis « Analyser » ou « Télécharger ».")
        ui["info"].setWordWrap(True)
        ui["info"].setObjectName("label_meta")
        pl.addWidget(ui["info"])

        opts = QHBoxLayout()
        opts.setSpacing(SPACE['sm'])
        ui["quality"] = SelectField(width=200,
                                    items=[(label, label) for label in VIDEO_QUALITIES])
        opts.addWidget(ui["quality"])
        ui["audio"] = QCheckBox("Audio seulement (MP3)")
        ui["audio"].toggled.connect(lambda on, q=ui["quality"]: q.setEnabled(not on))
        opts.addWidget(ui["audio"])
        opts.addStretch(1)
        pl.addLayout(opts)

        form = form_layout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        ui["dir"] = PathField(on_browse=lambda _=False, n=name: self._browse(n),
                              placeholder="Dossier de destination…")
        ui["dir"].setText(self.config.get(info["key"],
                                          self.config.get("download_directory")))
        form.addRow("Dossier", ui["dir"])
        ui["cookies"] = PathField(on_browse=lambda _=False, n=name: self._browse_cookies(n),
                                  placeholder="Fichier cookies (contenu privé) — optionnel")
        ui["cookies"].setText(self.config.get("cookie_file", ""))
        form.addRow("Cookies", ui["cookies"])
        pl.addLayout(form)

        btn = button(f"Télécharger depuis {name}", "primary",
                     lambda _=False, n=name: self._download(n), icon_name="download")
        btn.setMinimumHeight(HEIGHT["control"] - 2)
        pl.addWidget(btn)
        lay.addWidget(panel)
        lay.addStretch(1)

        self._tabs[name] = ui
        return w

    # ── Actions ──────────────────────────────────────────────────

    def _dropped(self, name, urls):
        if urls:
            self._tabs[name]["url"].setText(urls[0])

    def _browse(self, name):
        ui = self._tabs[name]
        d = QFileDialog.getExistingDirectory(self, "Choisir un dossier", ui["dir"].text())
        if d:
            ui["dir"].setText(d)

    def _browse_cookies(self, name):
        f, _ = QFileDialog.getOpenFileName(self, "Fichier cookies", "", "Tous les fichiers (*)")
        if f:
            self._tabs[name]["cookies"].setText(f)

    def _set_info(self, name, text):
        self._tabs[name]["info"].setText(text)

    def _analyze(self, name):
        ui = self._tabs[name]
        urls = extract_urls(ui["url"].text())
        if not urls:
            ui["info"].setText("❌ Entrez une URL valide.")
            return
        url = urls[0]
        ui["info"].setText("🔄 Récupération des informations…")
        proxy = self.config.get("proxy", "")
        cookies = ui["cookies"].text().strip()

        def work():
            try:
                opts = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 20}
                if proxy:
                    opts["proxy"] = proxy
                if cookies:
                    opts["cookiefile"] = cookies
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=False) or {}
                title = info.get("title") or "Sans titre"
                who = info.get("uploader") or info.get("channel") or "—"
                dur = format_duration(info.get("duration") or 0)
                text = f"✅ {title}\n   Durée : {dur} · Auteur : {who}"
            except Exception as e:
                text = f"❌ {friendly_error(str(e))}"
            self._info_ready.emit(name, text)

        threading.Thread(target=work, daemon=True).start()

    def _download(self, name):
        ui = self._tabs[name]
        urls = extract_urls(ui["url"].text())
        if not urls:
            QMessageBox.warning(self, "URL invalide", f"Entrez une URL {name} valide (https://…).")
            return
        url = urls[0]
        plat = detect_platform(url)
        if plat != name.lower():
            r = QMessageBox.question(
                self, "Autre plateforme",
                f"Cette URL ne ressemble pas à une URL {name} (détecté : {plat}).\nTélécharger quand même ?")
            if r != QMessageBox.StandardButton.Yes:
                return
        save_dir = ui["dir"].text().strip() or self.config.get("download_directory")
        audio = ui["audio"].isChecked()
        quality = dict(_QUALITY).get(ui["quality"].currentText(), VIDEO_QUALITIES[0])
        opts = {"format": "MP4", "audio_format": "MP3", "embed_thumb": True, "origin": "social"}
        ck = ui["cookies"].text().strip()
        if ck:
            opts["cookie_file"] = ck
        try:
            _, created = self.manager.add_download_ex(
                url, quality=quality, extract_audio=audio, save_dir=save_dir,
                options=opts, force_video=True)
        except ValueError:
            QMessageBox.warning(self, "URL invalide", url)
            return
        self.config.set(self.PLATFORMS[name]["key"], save_dir)
        self.status_lbl.setText(f"⬇ Ajouté ({name})" if created else "ℹ Déjà dans la liste")
        if created:
            ui["url"].clear()

    def _clear_completed(self):
        self.manager.clear_completed()
