"""Écran Paramètres — sections en cartes, colonne unique centrée.

Toutes les options sont lues par l'application ; l'enregistrement les applique
immédiatement (thème, services, tray, presse-papiers) via `settings_changed`.
"""

import os
import shutil
import secrets

from PySide6.QtCore import Signal
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from constants import DEFAULT_SETTINGS, VIDEO_QUALITY_CHOICES
from theme import HEIGHT, LAYOUT, SPACE, THEMES, theme_display_name
from ui.components import (PageHeader, SelectField, Switch, button, form_layout,
                           icon_button, section_label)

_QUALITIES = [(label, label) for label, _ in VIDEO_QUALITY_CHOICES]
_BROWSERS = ["", "chrome", "firefox", "edge", "brave", "opera", "chromium", "vivaldi", "safari"]


class SettingsPage(QWidget):
    settings_changed = Signal(set)          # clés modifiées

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self._build_ui()
        for sp in self.findChildren(QSpinBox):
            sp.setMaximumWidth(150)
        self._wire_dynamic()
        self._update_enabled()

    # ── Construction ─────────────────────────────────────────────

    def _section(self, title: str):
        """Carte de section : titre en petites capitales + formulaire aligné."""
        card = QFrame()
        card.setObjectName("panel")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(LAYOUT["card_pad_sm"], SPACE["md"] + SPACE["xs"] // 2, LAYOUT["card_pad_sm"], SPACE["md"] + SPACE["xs"] // 2)
        lay.setSpacing(SPACE['sm'] + 2)
        lay.addWidget(section_label(title))
        form = form_layout()
        form.setFieldGrowthPolicy(form.FieldGrowthPolicy.ExpandingFieldsGrow)
        lay.addLayout(form)
        return card, form

    def _row_with_browse(self, edit, folder=True):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(SPACE['sm'])
        row.addWidget(edit, 1)
        row.addWidget(icon_button(
            "folder" if folder else "list",
            (lambda: self._browse(edit)) if folder else (lambda: self._browse_file(edit)),
            tip="Choisir un dossier…" if folder else "Choisir un fichier…"))
        w = QWidget()
        w.setLayout(row)
        return w

    def _build_ui(self):
        c = self.config
        self.setObjectName("page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        head_wrap = QWidget()
        head = QVBoxLayout(head_wrap)
        head.setContentsMargins(LAYOUT["page"], SPACE["lg"] + SPACE["xs"], LAYOUT["page"], SPACE["md"])
        self.header = PageHeader(
            "Paramètres",
            "Chaque modification est appliquée immédiatement après enregistrement.",
            icon_name="gear")
        head.addWidget(self.header)
        layout.addWidget(head_wrap)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        content = QWidget()
        content.setMaximumWidth(920)
        cl = QVBoxLayout(content)
        cl.setContentsMargins(24, 0, 24, 24)
        cl.setSpacing(SPACE['md'])

        # Général
        g, f = self._section("Général")
        self.dl_dir = QLineEdit(c.get("download_directory", ""))
        f.addRow("Dossier de téléchargement :", self._row_with_browse(self.dl_dir))
        self.max_conc = QSpinBox(); self.max_conc.setRange(1, 20); self.max_conc.setValue(int(c.get("max_concurrent_downloads", 3)))
        self.max_conc.setFixedWidth(120)
        f.addRow("Téléchargements simultanés :", self.max_conc)
        self.segments = QSpinBox(); self.segments.setRange(1, 32); self.segments.setValue(int(c.get("default_segments", 8)))
        self.segments.setFixedWidth(120)
        self.segments.setToolTip("Connexions parallèles par fichier HTTP (appliqué aux nouveaux téléchargements)")
        f.addRow("Segments HTTP par fichier :", self.segments)
        self.auto_cat = Switch("Classer automatiquement par type (Videos, Music, Documents…)")
        self.auto_cat.setChecked(bool(c.get("auto_categorize", True)))
        f.addRow(self.auto_cat)
        self.clip_monitor = Switch("Proposer d'ajouter les URLs copiées dans le presse-papiers")
        self.clip_monitor.setChecked(bool(c.get("clipboard_monitoring", True)))
        f.addRow(self.clip_monitor)
        cl.addWidget(g)

        # Reprise automatique
        g, f = self._section("Reprise automatique")
        self.auto_retry_chk = Switch("Réessayer automatiquement les échecs temporaires (réseau, 429, 5xx)")
        self.auto_retry_chk.setChecked(bool(c.get("auto_retry_failed", True)))
        f.addRow(self.auto_retry_chk)
        self.auto_retry_max = QSpinBox(); self.auto_retry_max.setRange(1, 10); self.auto_retry_max.setValue(int(c.get("auto_retry_max", 3)))
        self.auto_retry_max.setFixedWidth(120)
        f.addRow("Tentatives maximum :", self.auto_retry_max)
        self.auto_retry_delay = QSpinBox(); self.auto_retry_delay.setRange(5, 300); self.auto_retry_delay.setSuffix(" s")
        self.auto_retry_delay.setValue(int(c.get("auto_retry_delay", 30)))
        self.auto_retry_delay.setFixedWidth(120)
        self.auto_retry_delay.setToolTip("Délai initial ; doublé à chaque nouvelle tentative")
        f.addRow("Délai initial :", self.auto_retry_delay)
        cl.addWidget(g)

        # Notifications / fenêtre
        g, f = self._section("Notifications et fenêtre")
        self.desktop_notif_chk = Switch("Notifications bureau (téléchargement terminé / échec)")
        self.desktop_notif_chk.setChecked(bool(c.get("desktop_notifications", True)))
        f.addRow(self.desktop_notif_chk)
        self.float_chk = Switch("Afficher la mini-fenêtre flottante au démarrage")
        self.float_chk.setChecked(bool(c.get("float_window_visible", True)))
        f.addRow(self.float_chk)
        self.tray_chk = Switch("Icône dans la barre des tâches")
        self.tray_chk.setChecked(bool(c.get("system_tray_enabled", True)))
        f.addRow(self.tray_chk)
        self.minimize_tray_chk = Switch("Fermer la fenêtre = réduire dans la barre des tâches")
        self.minimize_tray_chk.setChecked(bool(c.get("minimize_to_tray", True)))
        f.addRow(self.minimize_tray_chk)
        cl.addWidget(g)

        # Apparence
        g, f = self._section("Apparence")
        self.theme_combo = SelectField(width=200)
        for key in THEMES:
            self.theme_combo.addItem(theme_display_name(key), key)
        i = self.theme_combo.findData(c.get("theme", "midnight"))
        self.theme_combo.setCurrentIndex(max(0, i))
        f.addRow("Thème :", self.theme_combo)
        cl.addWidget(g)

        # Vitesse
        g, f = self._section("Limite de vitesse (globale, tous téléchargements)")
        self.speed_limit_chk = Switch("Activer la limite")
        self.speed_limit_chk.setChecked(bool(c.get("speed_limit_enabled", False)))
        f.addRow(self.speed_limit_chk)
        self.speed_limit_spin = QSpinBox(); self.speed_limit_spin.setRange(1, 1_000_000); self.speed_limit_spin.setSuffix(" Ko/s")
        self.speed_limit_spin.setValue(max(1, int(c.get("speed_limit_kbps", 0) or 1024)))
        f.addRow("Limite :", self.speed_limit_spin)
        cl.addWidget(g)

        # Vidéo
        g, f = self._section("Vidéo (yt-dlp) — valeurs par défaut de la page Téléchargements")
        self.vid_quality = SelectField(width=200)
        for label, val in _QUALITIES:
            self.vid_quality.addItem(label, val)
        self.vid_quality.setCurrentIndex(max(0, self.vid_quality.findData(c.get("video_default_quality", "best"))))
        f.addRow("Qualité par défaut :", self.vid_quality)
        self.extract_audio = Switch("Extraire l'audio seulement par défaut")
        self.extract_audio.setChecked(bool(c.get("video_extract_audio", False)))
        f.addRow(self.extract_audio)
        self.aria2_chk = Switch("Utiliser aria2c comme téléchargeur externe")
        self.aria2_chk.setChecked(bool(c.get("use_aria2c", False)))
        if not shutil.which("aria2c"):
            self.aria2_chk.setEnabled(False)
            self.aria2_chk.setToolTip("aria2c n'est pas installé")
        f.addRow(self.aria2_chk)
        self.browser_cookies = SelectField(width=220)
        for b in _BROWSERS:
            self.browser_cookies.addItem(b or "Aucun", b)
        self.browser_cookies.setCurrentIndex(max(0, self.browser_cookies.findData(c.get("browser_cookies", ""))))
        self.browser_cookies.setToolTip("Réutilise la session de votre navigateur (vidéos privées / restreintes)")
        f.addRow("Cookies du navigateur :", self.browser_cookies)
        cl.addWidget(g)

        # Réseau
        g, f = self._section("Réseau")
        self.proxy_input = QLineEdit(c.get("proxy", ""))
        self.proxy_input.setPlaceholderText("http://127.0.0.1:8080  (SOCKS : vidéos uniquement)")
        f.addRow("Proxy :", self.proxy_input)
        self.cookie_input = QLineEdit(c.get("cookie_file", ""))
        f.addRow("Fichier cookies (Netscape) :", self._row_with_browse(self.cookie_input, folder=False))
        self.ua_input = QLineEdit(c.get("user_agent", ""))
        f.addRow("User-Agent :", self.ua_input)
        self.timeout_spin = QSpinBox(); self.timeout_spin.setRange(5, 300); self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setValue(int(c.get("connection_timeout", 30)))
        f.addRow("Délai de connexion :", self.timeout_spin)
        self.retry_spin = QSpinBox(); self.retry_spin.setRange(1, 20); self.retry_spin.setValue(int(c.get("retry_attempts", 5)))
        self.retry_spin.setToolTip("Nouvelles tentatives immédiates par segment avant d'échouer")
        f.addRow("Tentatives par segment :", self.retry_spin)
        self.ssl_chk = Switch("Vérifier les certificats SSL (recommandé)")
        self.ssl_chk.setChecked(bool(c.get("verify_ssl", True)))
        f.addRow(self.ssl_chk)
        cl.addWidget(g)

        # Services
        g, f = self._section("Services intégrés")
        self.intercept_chk = Switch("Interception navigateur (extension)")
        self.intercept_chk.setChecked(bool(c.get("browser_intercept_enabled", True)))
        f.addRow(self.intercept_chk)
        self.intercept_port = QSpinBox(); self.intercept_port.setRange(1024, 65535); self.intercept_port.setValue(int(c.get("browser_intercept_port", 9876)))
        f.addRow("Port d'interception :", self.intercept_port)
        self.dashboard_chk = Switch("Tableau de bord web")
        self.dashboard_chk.setChecked(bool(c.get("web_dashboard_enabled", True)))
        f.addRow(self.dashboard_chk)
        self.dashboard_port = QSpinBox(); self.dashboard_port.setRange(1024, 65535); self.dashboard_port.setValue(int(c.get("web_dashboard_port", 8080)))
        f.addRow("Port du tableau de bord :", self.dashboard_port)
        self.lan_chk = Switch("Accessible depuis le réseau local (jeton obligatoire)")
        self.lan_chk.setChecked(bool(c.get("web_dashboard_lan", False)))
        f.addRow(self.lan_chk)
        tok_row = QHBoxLayout()
        self.token_lbl = QLabel()
        tok_row.addWidget(self.token_lbl, 1)
        tok_row.addWidget(button("Régénérer le jeton", "secondary", self._regen_token,
                                 icon_name="refresh",
                                 tip="Invalide l'ancienne extension : régénérez-la ensuite"))
        w = QWidget(); w.setLayout(tok_row); tok_row.setContentsMargins(0, 0, 0, 0)
        f.addRow("Jeton d'accès :", w)
        self._refresh_token_label()
        cl.addWidget(g)

        cl.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        bottom = QFrame()
        bottom.setObjectName("toolbar")
        btns = QHBoxLayout(bottom)
        btns.setContentsMargins(24, 10, 24, 10)
        btns.setSpacing(SPACE['sm'])
        self.save_btn = button("Enregistrer", "primary", self._save,
                               icon_name="check",
                               tip="Enregistrer et appliquer immédiatement")
        self.save_btn.setMinimumHeight(HEIGHT["control"])
        self.save_btn.setMinimumWidth(200)
        btns.addWidget(self.save_btn)
        btns.addWidget(button("Valeurs par défaut", "secondary", self._reset,
                              tip="Réinitialise tous les paramètres"))
        btns.addStretch(1)
        self.dirty_hint = QLabel("Modifications non enregistrées")
        self.dirty_hint.setObjectName("hint")
        self.dirty_hint.setVisible(False)
        btns.addWidget(self.dirty_hint)
        layout.addWidget(bottom)

    # ── Dynamique ────────────────────────────────────────────────

    def _wire_dynamic(self):
        for chk in (self.auto_retry_chk, self.speed_limit_chk, self.intercept_chk, self.dashboard_chk):
            chk.toggled.connect(self._update_enabled)

    def _update_enabled(self, *_):
        self.auto_retry_max.setEnabled(self.auto_retry_chk.isChecked())
        self.auto_retry_delay.setEnabled(self.auto_retry_chk.isChecked())
        self.speed_limit_spin.setEnabled(self.speed_limit_chk.isChecked())
        self.intercept_port.setEnabled(self.intercept_chk.isChecked())
        self.dashboard_port.setEnabled(self.dashboard_chk.isChecked())
        self.lan_chk.setEnabled(self.dashboard_chk.isChecked())

    def _refresh_token_label(self):
        t = self.config.get("api_token", "")
        self.token_lbl.setText(f"{t[:4]}…{t[-4:]}" if t else "—")

    def _regen_token(self):
        r = QMessageBox.question(self, "Régénérer le jeton",
                                 "L'extension navigateur et le tableau de bord devront être rouverts/régénérés.\nContinuer ?")
        if r == QMessageBox.StandardButton.Yes:
            self.config.set("api_token", secrets.token_urlsafe(24))
            self._refresh_token_label()
            self.settings_changed.emit({"api_token"})

    def _browse(self, w):
        folder = QFileDialog.getExistingDirectory(self, "Choisir un dossier", w.text())
        if folder:
            w.setText(folder)

    def _browse_file(self, w):
        file, _ = QFileDialog.getOpenFileName(self, "Choisir un fichier", w.text())
        if file:
            w.setText(file)

    # ── Validation / enregistrement ──────────────────────────────

    def _validate(self):
        d = self.dl_dir.text().strip()
        if not d:
            return "Le dossier de téléchargement est obligatoire."
        try:
            os.makedirs(d, exist_ok=True)
            if not os.access(d, os.W_OK):
                return "Le dossier de téléchargement n'est pas accessible en écriture."
        except OSError as e:
            return f"Dossier de téléchargement invalide : {e}"
        if self.intercept_chk.isChecked() and self.dashboard_chk.isChecked() \
                and self.intercept_port.value() == self.dashboard_port.value():
            return "Les ports d'interception et du tableau de bord doivent être différents."
        ck = self.cookie_input.text().strip()
        if ck and not os.path.isfile(ck):
            return "Le fichier de cookies n'existe pas."
        px = self.proxy_input.text().strip()
        if px and "://" not in px:
            return "Proxy invalide : indiquez le schéma (http://hôte:port)."
        if not self.ua_input.text().strip():
            return "Le User-Agent ne peut pas être vide."
        return ""

    def _collect(self) -> dict:
        return {
            "download_directory": self.dl_dir.text().strip(),
            "max_concurrent_downloads": self.max_conc.value(),
            "default_segments": self.segments.value(),
            "auto_categorize": self.auto_cat.isChecked(),
            "clipboard_monitoring": self.clip_monitor.isChecked(),
            "theme": self.theme_combo.currentData(),
            "speed_limit_enabled": self.speed_limit_chk.isChecked(),
            "speed_limit_kbps": self.speed_limit_spin.value(),
            "video_default_quality": self.vid_quality.currentData(),
            "video_extract_audio": self.extract_audio.isChecked(),
            "use_aria2c": self.aria2_chk.isChecked(),
            "browser_cookies": self.browser_cookies.currentData(),
            "proxy": self.proxy_input.text().strip(),
            "cookie_file": self.cookie_input.text().strip(),
            "user_agent": self.ua_input.text().strip(),
            "connection_timeout": self.timeout_spin.value(),
            "retry_attempts": self.retry_spin.value(),
            "verify_ssl": self.ssl_chk.isChecked(),
            "browser_intercept_enabled": self.intercept_chk.isChecked(),
            "browser_intercept_port": self.intercept_port.value(),
            "web_dashboard_enabled": self.dashboard_chk.isChecked(),
            "web_dashboard_port": self.dashboard_port.value(),
            "web_dashboard_lan": self.lan_chk.isChecked(),
            "system_tray_enabled": self.tray_chk.isChecked(),
            "minimize_to_tray": self.minimize_tray_chk.isChecked(),
            "auto_retry_failed": self.auto_retry_chk.isChecked(),
            "auto_retry_max": self.auto_retry_max.value(),
            "auto_retry_delay": self.auto_retry_delay.value(),
            "desktop_notifications": self.desktop_notif_chk.isChecked(),
            "float_window_visible": self.float_chk.isChecked(),
        }

    def _save(self):
        err = self._validate()
        if err:
            QMessageBox.warning(self, "Paramètres invalides", err)
            return
        new = self._collect()
        if new["web_dashboard_lan"] and not self.config.get("web_dashboard_lan"):
            r = QMessageBox.warning(
                self, "Accès réseau local",
                "Le tableau de bord sera joignable depuis votre réseau (protégé par le jeton).\nContinuer ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return
        changed = {k for k, v in new.items() if self.config.get(k) != v}
        self.config.update(new)
        self.settings_changed.emit(changed)

    def _reset(self):
        r = QMessageBox.question(self, "Valeurs par défaut",
                                 "Réinitialiser tous les paramètres ?\n(Le jeton d'accès est conservé.)")
        if r != QMessageBox.StandardButton.Yes:
            return
        keep = {"api_token": self.config.get("api_token")}
        changed = {k for k, v in DEFAULT_SETTINGS.items() if self.config.get(k) != v}
        self.config.update({**DEFAULT_SETTINGS, **keep})
        self.settings_changed.emit(changed)
