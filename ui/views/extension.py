"""Écran Extension navigateur — état du service, génération et installation.

Deux colonnes : à gauche l'état (ports, jeton, fichiers générés) et les actions,
à droite les instructions d'installation Chrome/Firefox.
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
    QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QTextEdit,
    QVBoxLayout, QWidget,
)

from constants import CHROME_DIR, FIREFOX_DIR, APP_VERSION
from extension.generator import generate_browser_extension
from ui.components import (ActionRow, PageHeader, TwoColumns, button,
                           form_layout, section_label)
from theme import HEIGHT, LAYOUT, SPACE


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
        self.setObjectName("page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(LAYOUT["page"], SPACE["lg"] + SPACE["xs"], LAYOUT["page"], SPACE["lg"])
        layout.setSpacing(SPACE['md'])

        layout.addWidget(PageHeader(
            "Extension navigateur",
            f"Chrome / Edge / Brave (MV3) et Firefox (MV2) — clic droit "
            f"« Télécharger avec PyDM ». Version {APP_VERSION}.",
            icon_name="puzzle"))


        # ── Colonne gauche : état + actions ─────────────────────────
        left = QFrame()
        left.setObjectName("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"])
        ll.setSpacing(SPACE['md'])

        ll.addWidget(section_label("État du service"))
        form = form_layout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        self.port_lbl = QLabel()
        self.port_lbl.setObjectName("label_mono")
        self.dash_lbl = QLabel()
        self.dash_lbl.setObjectName("label_mono")
        self.gen_lbl = QLabel()
        self.gen_lbl.setObjectName("label_body")
        form.addRow("Port d'interception", self.port_lbl)
        form.addRow("Tableau de bord", self.dash_lbl)
        form.addRow("Extension générée", self.gen_lbl)
        ll.addLayout(form)
        hint = QLabel("Les ports et le jeton se règlent dans Paramètres → Services intégrés.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        ll.addWidget(hint)

        self.gen_btn = button("Générer / mettre à jour les extensions", "primary",
                              self._generate, icon_name="puzzle",
                              tip="Réécrit les fichiers avec le port et le jeton actuels")
        self.gen_btn.setMinimumHeight(HEIGHT["control"])
        self.test_btn = button("Tester la connexion", "secondary", self._test,
                               icon_name="link",
                               tip="Vérifie que le serveur d'interception répond avec le jeton")
        self.gen_btn.setSizePolicy(QSizePolicy.Policy.Expanding,
                                   QSizePolicy.Policy.Fixed)
        self.actions_main = ActionRow([self.gen_btn, self.test_btn])
        ll.addWidget(self.actions_main)

        self.status_area = QTextEdit()
        self.status_area.setReadOnly(True)
        self.status_area.setMinimumHeight(120)
        self.status_area.setObjectName("console")
        self.status_area.setPlaceholderText(
            "Journal des opérations…\n« Générer » réécrit les manifestes Chrome et "
            "Firefox avec le port et le jeton courants ; les chemins s'affichent ici.")
        ll.addWidget(self.status_area, 1)

        self.actions_dirs = ActionRow([
            button("Dossier Chrome", "ghost",
                   lambda: self._open(CHROME_DIR), icon_name="folder"),
            button("Dossier Firefox", "ghost",
                   lambda: self._open(FIREFOX_DIR), icon_name="folder"),
            button("Copier le chemin", "ghost",
                   lambda: QGuiApplication.clipboard().setText(str(CHROME_DIR)),
                   icon_name="copy", tip="Copie le chemin du dossier Chrome"),
            button("Tableau de bord", "ghost",
                   self.open_dashboard_requested.emit, icon_name="globe"),
        ])
        ll.addWidget(self.actions_dirs)

        # ── Colonne droite : installation pas à pas ────────────────
        right = QFrame()
        right.setObjectName("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"], LAYOUT["card_pad_sm"])
        rl.setSpacing(SPACE['sm'] + 2)
        rl.addWidget(section_label("Installation"))
        steps = (
            ("Chrome / Edge / Brave",
             "Ouvrez <code>chrome://extensions</code>, activez le <i>Mode développeur</i>, "
             "puis « Charger l'extension non empaquetée » et choisissez le dossier "
             "<b>chrome</b>."),
            ("Firefox",
             "Ouvrez <code>about:debugging#/runtime/this-firefox</code>, cliquez sur "
             "« Charger un module complémentaire temporaire » et choisissez "
             "<b>firefox/manifest.json</b>."),
            ("Jeton d'accès",
             "L'extension embarque votre jeton. Régénérez-la après tout changement de "
             "port ou de jeton (Paramètres → Services intégrés)."),
        )
        for i, (title, text) in enumerate(steps, 1):
            step = QFrame()
            step.setObjectName("card")
            sl = QHBoxLayout(step)
            sl.setContentsMargins(SPACE["md"], SPACE["sm"] + 2, SPACE["md"],
                                 SPACE["sm"] + 2)
            sl.setSpacing(SPACE['sm'] + 2)
            num = QLabel(str(i))
            num.setObjectName("chip")
            num.setFixedSize(HEIGHT["icon_lg"], HEIGHT["icon_lg"])
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sl.addWidget(num, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(SPACE['xs'] // 2)
            t = QLabel(title)
            t.setObjectName("label_title")
            d = QLabel(text)
            d.setObjectName("label_body")
            d.setWordWrap(True)
            d.setTextFormat(Qt.TextFormat.RichText)
            col.addWidget(t)
            col.addWidget(d)
            sl.addLayout(col, 1)
            rl.addWidget(step)
        rl.addStretch(1)
        columns = TwoColumns(left, right, stretch=(3, 2))
        scroll = QScrollArea()
        scroll.setObjectName("page")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(columns)
        layout.addWidget(scroll, 1)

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
