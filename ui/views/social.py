"""
PyDM Ultimate v4.2 — Page Réseaux sociaux (Pinterest, Instagram, Facebook, TikTok)
Téléchargements via le DownloadManager (pause/reprise, historique, retry).
"""

import threading

import yt_dlp
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QTabWidget, QVBoxLayout, QWidget,
)

from constants import VIDEO_QUALITIES
from models import DownloadType
from themes import T
from ui.card_list import CardList
from ui.widgets import DropZone, make_btn
from utils import detect_platform, extract_urls, format_duration, friendly_error

_QUALITY = [(label, label) for label in VIDEO_QUALITIES]
_SOCIAL = ("pinterest", "instagram", "facebook", "tiktok")


class SocialMediaPage(QWidget):
    PLATFORMS = {
        "Pinterest": {"icon": "📌", "key": "pinterest_output_dir"},
        "Instagram": {"icon": "📸", "key": "ig_output_dir"},
        "Facebook":  {"icon": "👤", "key": "fb_output_dir"},
        "TikTok":    {"icon": "🎵", "key": "tiktok_output_dir"},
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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        title = QLabel("📲 Réseaux sociaux")
        title.setObjectName("page_title")
        layout.addWidget(title)
        sub = QLabel("Pinterest • Instagram • Facebook • TikTok — propulsé par yt-dlp")
        sub.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        layout.addWidget(sub)

        self.tabs = QTabWidget()
        for name, info in self.PLATFORMS.items():
            self.tabs.addTab(self._build_tab(name), f"{info['icon']} {name}")
        layout.addWidget(self.tabs)

        lbl = QLabel("TÉLÉCHARGEMENTS")
        lbl.setObjectName("section_label")
        layout.addWidget(lbl)
        self.cards = CardList(
            self.manager,
            lambda i: i.download_type == DownloadType.VIDEO and (
                i.platform in _SOCIAL or i.options.get("origin") == "social"),
            "Aucun téléchargement de réseau social.")
        layout.addWidget(self.cards, 1)

        ctrl = QHBoxLayout()
        ctrl.addWidget(make_btn("🧹 Retirer les terminés", "btn_secondary", self._clear_completed))
        ctrl.addStretch()
        self.status_lbl = QLabel()
        self.status_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        ctrl.addWidget(self.status_lbl)
        layout.addLayout(ctrl)
        self.cards.message.connect(self.status_lbl.setText)

    def _build_tab(self, name: str) -> QWidget:
        info = self.PLATFORMS[name]
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        ui = {}

        row = QHBoxLayout()
        ui["url"] = QLineEdit()
        ui["url"].setPlaceholderText(f"URL {name}…")
        ui["url"].setClearButtonEnabled(True)
        ui["url"].returnPressed.connect(lambda n=name: self._download(n))
        row.addWidget(ui["url"])
        row.addWidget(make_btn("🔍 Analyser", "btn_secondary", lambda _=False, n=name: self._analyze(n),
                               tip="Affiche le titre, la durée et l'auteur"))
        lay.addLayout(row)

        dz = DropZone()
        dz.urls_dropped.connect(lambda urls, n=name: self._dropped(n, urls))
        lay.addWidget(dz)

        ui["info"] = QLabel(f"Collez une URL {name} puis « Analyser » ou « Télécharger ».")
        ui["info"].setWordWrap(True)
        ui["info"].setStyleSheet(f"color:{T('text2')}; font-size:12px; padding:4px;")
        lay.addWidget(ui["info"])

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Qualité :"))
        ui["quality"] = QComboBox()
        for label, _ in _QUALITY:
            ui["quality"].addItem(label)
        opts.addWidget(ui["quality"])
        ui["audio"] = QCheckBox("Audio seulement (MP3)")
        ui["audio"].toggled.connect(lambda on, q=ui["quality"]: q.setEnabled(not on))
        opts.addWidget(ui["audio"])
        opts.addStretch()
        lay.addLayout(opts)

        d = QHBoxLayout()
        d.addWidget(QLabel("Dossier :"))
        ui["dir"] = QLineEdit(self.config.get(info["key"], self.config.get("download_directory")))
        d.addWidget(ui["dir"], 1)
        d.addWidget(make_btn("📂", "btn_secondary", lambda _=False, n=name: self._browse(n), tip="Choisir un dossier"))
        lay.addLayout(d)

        p = QHBoxLayout()
        p.addWidget(QLabel("Cookies :"))
        ui["cookies"] = QLineEdit(self.config.get("cookie_file", ""))
        ui["cookies"].setPlaceholderText("Fichier cookies (contenu privé) — optionnel")
        p.addWidget(ui["cookies"], 1)
        p.addWidget(make_btn("📂", "btn_secondary", lambda _=False, n=name: self._browse_cookies(n)))
        lay.addLayout(p)

        btn = make_btn(f"⬇ Télécharger depuis {name}", "btn_primary", lambda _=False, n=name: self._download(n))
        btn.setMinimumHeight(38)
        lay.addWidget(btn)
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
