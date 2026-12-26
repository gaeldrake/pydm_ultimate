"""
PyDM Ultimate v4.2 — Page Extension navigateur
"""

import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QFormLayout, QGroupBox, QHBoxLayout, QLabel, QTextEdit, QVBoxLayout, QWidget,
)

from constants import CHROME_DIR, FIREFOX_DIR
from extension.generator import generate_browser_extension
from themes import T
from ui.widgets import make_btn


class ExtensionPage(QWidget):
    _gen_done = Signal(bool, str)        # worker → thread UI
    _test_done = Signal(str)
    open_dashboard_requested = Signal()

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self._busy = False
        self._build_ui()
        self._gen_done.connect(self._on_generated)
        self._test_done.connect(self._append)
        self.refresh()

    def _append(self, msg: str):
        self.status_area.append(msg)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        title = QLabel("🧩 Extension navigateur")
        title.setObjectName("page_title")
        layout.addWidget(title)
        sub = QLabel("Chrome / Edge / Brave (MV3) et Firefox (MV2) — clic droit « Télécharger avec PyDM », "
                     "interception optionnelle des téléchargements du navigateur.")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        layout.addWidget(sub)

        info = QGroupBox("État")
        f = QFormLayout(info)
        self.port_lbl = QLabel()
        self.dash_lbl = QLabel()
        self.gen_lbl = QLabel()
        f.addRow("Port d'interception :", self.port_lbl)
        f.addRow("Port du tableau de bord :", self.dash_lbl)
        f.addRow("Extension générée :", self.gen_lbl)
        hint = QLabel("Les ports se règlent dans Paramètres → Services intégrés.")
        hint.setStyleSheet(f"color:{T('text3')}; font-size:11px;")
        f.addRow("", hint)
        layout.addWidget(info)

        row = QHBoxLayout()
        self.gen_btn = make_btn("⚡ Générer / mettre à jour les extensions", "btn_primary", self._generate,
                                tip="Réécrit les fichiers avec le port et le jeton actuels")
        self.gen_btn.setMinimumHeight(44)
        row.addWidget(self.gen_btn, 1)
        self.test_btn = make_btn("🔌 Tester la connexion", "btn_secondary", self._test,
                                 tip="Vérifie que le serveur d'interception répond avec le jeton")
        self.test_btn.setMinimumHeight(44)
        row.addWidget(self.test_btn)
        layout.addLayout(row)

        self.status_area = QTextEdit()
        self.status_area.setReadOnly(True)
        self.status_area.setFixedHeight(120)
        layout.addWidget(self.status_area)

        box = QGroupBox("Installation")
        bl = QVBoxLayout(box)
        for text in (
            "🌐 <b>Chrome / Edge / Brave</b> : ouvrez <code>chrome://extensions</code>, activez le "
            "<i>Mode développeur</i>, « Charger l'extension non empaquetée », choisissez le dossier <b>chrome</b>.",
            "🦊 <b>Firefox</b> : ouvrez <code>about:debugging#/runtime/this-firefox</code>, "
            "« Charger un module complémentaire temporaire », choisissez <b>firefox/manifest.json</b>.",
            "🔑 L'extension contient votre jeton d'accès : <b>régénérez-la</b> si vous changez le port ou le jeton.",
        ):
            lbl = QLabel(text)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(f"color:{T('text1')}; padding:4px;")
            bl.addWidget(lbl)
        layout.addWidget(box)
        layout.addStretch()

        btns = QHBoxLayout()
        btns.addWidget(make_btn("📂 Dossier Chrome", "btn_secondary", lambda: self._open(CHROME_DIR)))
        btns.addWidget(make_btn("📂 Dossier Firefox", "btn_secondary", lambda: self._open(FIREFOX_DIR)))
        btns.addWidget(make_btn("📋 Copier le chemin Chrome", "btn_secondary",
                                lambda: QGuiApplication.clipboard().setText(str(CHROME_DIR))))
        btns.addWidget(make_btn("🌐 Tableau de bord", "btn_secondary", self.open_dashboard_requested.emit))
        layout.addLayout(btns)

    # ── Données ──────────────────────────────────────────────────

    def refresh(self):
        self.port_lbl.setText(str(self.config.get("browser_intercept_port", 9876)))
        self.dash_lbl.setText(str(self.config.get("web_dashboard_port", 8080)))
        manifest = CHROME_DIR / "manifest.json"
        if manifest.exists():
            ts = datetime.fromtimestamp(manifest.stat().st_mtime).strftime("%d/%m/%Y %H:%M")
            try:
                cfg = (CHROME_DIR / "config.js").read_text(encoding="utf-8")
                stale = (f'"port": {self.config.get("browser_intercept_port")}' not in cfg
                         or self.config.get("api_token") not in cfg)
            except OSError:
                stale = True
            self.gen_lbl.setText(f"oui ({ts})" + (" — ⚠ à régénérer (port/jeton modifié)" if stale else ""))
        else:
            self.gen_lbl.setText("non — cliquez sur « Générer »")

    def _open(self, path):
        os.makedirs(path, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ── Génération ───────────────────────────────────────────────

    def _generate(self):
        if self._busy:
            return
        self._busy = True
        self.gen_btn.setEnabled(False)
        self.status_area.clear()
        self._append("🔄 Génération…")
        port = int(self.config.get("browser_intercept_port", 9876))
        dash = int(self.config.get("web_dashboard_port", 8080))
        token = self.config.get("api_token", "")

        def work():
            try:
                r = generate_browser_extension(port, token, dash)
                msg = f"✅ Chrome : {r['chrome']}\n✅ Firefox : {r['firefox']}"
                if not r.get("icons", True):
                    msg += ("\n⚠ Pillow absent : icônes non générées "
                            "(pip install Pillow)")
                self._gen_done.emit(True, msg + "\n🎉 Extensions prêtes.")
            except Exception as e:
                self._gen_done.emit(False, f"❌ Erreur : {e}")

        threading.Thread(target=work, daemon=True).start()

    def _on_generated(self, ok: bool, msg: str):
        self._busy = False
        self.gen_btn.setEnabled(True)
        self._append(msg)
        self.refresh()

    # ── Test de connexion ────────────────────────────────────────

    def _test(self):
        self.test_btn.setEnabled(False)
        port = int(self.config.get("browser_intercept_port", 9876))
        token = self.config.get("api_token", "")
        self._append(f"🔌 Test de 127.0.0.1:{port}…")

        def work():
            msg = ""
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/stats", headers={"X-PyDM-Token": token})
                with urllib.request.urlopen(req, timeout=3) as r:
                    data = json.loads(r.read().decode())
                msg = f"✅ Connecté — {data.get('active', 0)} téléchargement(s) actif(s)"
            except urllib.error.HTTPError as e:
                msg = "❌ Jeton refusé" if e.code == 401 else f"❌ Erreur HTTP {e.code}"
            except Exception:
                msg = "❌ Serveur injoignable — activé dans Paramètres ? port occupé ?"
            self._test_done.emit(msg)

        threading.Thread(target=work, daemon=True).start()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(3500, lambda: self.test_btn.setEnabled(True))
