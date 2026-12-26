"""
PyDM Ultimate v4.2 — Fenêtre principale
Thème appliqué en direct, services redémarrés à chaud, notifications, bandeau presse-papiers
non bloquant, raccourcis fonctionnels, glisser-déposer multi-URLs.
"""

import base64
import logging
import webbrowser
from functools import partial
from typing import Optional

from PySide6.QtCore import QByteArray, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QColor, QDragEnterEvent, QDropEvent, QGuiApplication, QIcon, QKeySequence,
    QPainter, QPen, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox,
    QProgressBar, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

import themes as themes_mod
from config import ConfigManager
from constants import APP_NAME, APP_VERSION
from managers.download_manager import DownloadManager
from models import DownloadStatus
from services.browser_intercept import BrowserInterceptServer
from services.web_dashboard import WebDashboard
from themes import T, build_stylesheet
from ui.float_window import FloatWindow
from ui.pages.downloads_page import DownloadsPage
from ui.pages.extension_page import ExtensionPage
from ui.pages.history_page import HistoryPage
from ui.pages.settings_page import SettingsPage
from ui.pages.social_page import SocialMediaPage
from ui.pages.youtube_page import YouTubePage
from ui.widgets import make_btn, urls_from_mime
from utils import extract_urls, format_speed, is_valid_url

logger = logging.getLogger("PyDM_Ultimate")

_NAV = [
    ("downloads", "📥  Téléchargements", "Ctrl+1"),
    ("youtube",   "▶  YouTube Pro",      "Ctrl+2"),
    ("social",    "📲  Réseaux sociaux",  "Ctrl+3"),
    ("extension", "🧩  Extension",        "Ctrl+4"),
    ("history",   "📋  Historique",       "Ctrl+5"),
    ("settings",  "⚙  Paramètres",       "Ctrl+6"),
]
_INTERCEPT_KEYS = {"browser_intercept_enabled", "browser_intercept_port", "api_token"}
_DASH_KEYS = {"web_dashboard_enabled", "web_dashboard_port", "web_dashboard_lan", "api_token"}
_YT_KEYS = {"yt_video_quality", "yt_audio_quality", "yt_video_format", "yt_audio_format",
            "yt_sponsorblock", "yt_embed_thumbnail", "yt_write_subs", "yt_sub_lang",
            "yt_prefer_playlist_folder", "video_default_quality", "video_extract_audio"}


class MainWindow(QMainWindow):
    _intercepted = Signal(str, object)           # thread Flask → thread UI

    def __init__(self, config: ConfigManager = None):
        super().__init__()
        self.config = config or ConfigManager()
        themes_mod.CURRENT_THEME = self.config.get("theme", "midnight")
        self.manager = DownloadManager(self.config)
        self.intercept_server: Optional[BrowserInterceptServer] = None
        self.web_dashboard: Optional[WebDashboard] = None
        self._tray: Optional[QSystemTrayIcon] = None
        self._float_win: Optional[FloatWindow] = None
        self._current_page = "downloads"
        self._clip_seen = set()
        self._clip_url = ""
        self._notified_fail = set()
        self._down = False

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(1100, 700)
        self.resize(1400, 850)
        self.setAcceptDrops(True)
        geo = self.config.get("window_geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray(base64.b64decode(geo)))
            except Exception:
                pass

        self._intercepted.connect(self._on_url_intercepted)
        self._build_ui()
        self._setup_tray()
        self._setup_shortcuts()
        self._start_services()
        self._setup_float()
        self.manager.ui_event.connect(self._on_manager_event)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_sidebar)
        self._timer.start(1000)
        self._clip_timer = QTimer(self)
        self._clip_timer.timeout.connect(self._check_clipboard)
        self._clip_timer.start(1500)

    # ── Glisser-déposer ──────────────────────────────────────────

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent):
        urls = urls_from_mime(e.mimeData())
        if urls:
            self._navigate("downloads")
            self._pages["downloads"].add_urls(urls)
            self.statusBar().showMessage(f"✅ {len(urls)} URL(s) reçue(s)", 4000)
        e.acceptProposedAction()

    # ── Construction de l'interface ──────────────────────────────

    def _build_ui(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._build_clip_banner(outer)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._build_sidebar())
        self._stack = QStackedWidget()
        self._pages = {
            "downloads": DownloadsPage(self.manager, self.config),
            "youtube":   YouTubePage(self.config, self.manager),
            "social":    SocialMediaPage(self.config, self.manager),
            "extension": ExtensionPage(self.config),
            "history":   HistoryPage(self.manager),
            "settings":  SettingsPage(self.config),
        }
        for page in self._pages.values():
            self._stack.addWidget(page)
        self._pages["settings"].settings_changed.connect(self._on_settings_changed)
        self._pages["extension"].open_dashboard_requested.connect(self._open_dashboard)
        row.addWidget(self._stack, 1)
        outer.addLayout(row, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage(f"PyDM Ultimate v{APP_VERSION} prêt")
        self._navigate(self._current_page)

    def _build_clip_banner(self, outer):
        self._clip_banner = QFrame()
        self._clip_banner.setObjectName("card")
        bl = QHBoxLayout(self._clip_banner)
        bl.setContentsMargins(14, 8, 14, 8)
        self._clip_lbl = QLabel()
        bl.addWidget(self._clip_lbl, 1)
        bl.addWidget(make_btn("⬇ Télécharger", "btn_primary", self._clip_accept))
        bl.addWidget(make_btn("Ignorer", "btn_secondary", self._clip_dismiss))
        self._clip_banner.hide()
        outer.addWidget(self._clip_banner)

    def _build_sidebar(self) -> QFrame:
        sb = QFrame()
        sb.setObjectName("sidebar")
        sb.setFixedWidth(220)
        lay = QVBoxLayout(sb)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(2)

        logo = QWidget()
        ll = QVBoxLayout(logo)
        ll.setContentsMargins(8, 4, 8, 12)
        t = QLabel("⬇ PyDM Ultimate"); t.setObjectName("logo_title")
        s = QLabel(f"v{APP_VERSION} · MANAGER"); s.setObjectName("logo_sub")
        ll.addWidget(t); ll.addWidget(s)
        lay.addWidget(logo)
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine); sep.setStyleSheet(f"color:{T('border')};")
        lay.addWidget(sep)
        lay.addSpacing(8)

        self._nav_btns = {}
        for pid, label, key in _NAV:
            b = make_btn(f"  {label}", "nav_btn", partial(self._navigate, pid), tip=f"{label.strip()} ({key})")
            b.setMinimumHeight(40)
            lay.addWidget(b)
            self._nav_btns[pid] = b

        lay.addSpacing(12)
        sep2 = QFrame(); sep2.setFrameShape(QFrame.Shape.HLine); sep2.setStyleSheet(f"color:{T('border')};")
        lay.addWidget(sep2)
        lay.addSpacing(8)
        lbl = QLabel("ÉTAT DES SERVICES"); lbl.setObjectName("section_label")
        lay.addWidget(lbl)
        self.service_status_lbl = QLabel()
        self.service_status_lbl.setWordWrap(True)
        self.service_status_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px; padding:0 8px;")
        lay.addWidget(self.service_status_lbl)

        lay.addSpacing(8)
        lbl = QLabel("PROGRESSION GLOBALE"); lbl.setObjectName("section_label")
        lay.addWidget(lbl)
        self._global_progress = QProgressBar()
        self._global_progress.setRange(0, 100)
        self._global_progress.setFixedHeight(6)
        self._global_progress.setTextVisible(False)
        lay.addWidget(self._global_progress)
        self._global_prog_lbl = QLabel("Aucun téléchargement actif")
        self._global_prog_lbl.setStyleSheet(f"color:{T('text2')}; font-size:10px; padding:0 2px;")
        lay.addWidget(self._global_prog_lbl)
        lay.addSpacing(4)
        self.sidebar_stats_lbl = QLabel()
        self.sidebar_stats_lbl.setWordWrap(True)
        self.sidebar_stats_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px; padding:0 8px;")
        lay.addWidget(self.sidebar_stats_lbl)

        lay.addStretch()
        self._float_btn = make_btn("⊞  Fenêtre flottante", "btn_secondary", self._toggle_float,
                                   tip="Afficher / masquer la mini-fenêtre")
        lay.addWidget(self._float_btn)
        lay.addSpacing(4)
        lay.addWidget(make_btn("🌐 Dashboard web", "btn_secondary", self._open_dashboard))
        lay.addSpacing(4)
        lay.addWidget(make_btn("Quitter", "btn_danger", self._on_exit, tip="Ctrl+Q"))
        return sb

    def _navigate(self, page_id: str):
        if page_id not in self._pages:
            return
        self._current_page = page_id
        self._stack.setCurrentWidget(self._pages[page_id])
        page = self._pages[page_id]
        if page_id == "history":
            page.refresh()
        elif page_id == "extension":
            page.refresh()
        for pid, btn in self._nav_btns.items():
            btn.setObjectName("nav_btn_active" if pid == page_id else "nav_btn")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _apply_theme(self):
        """Thème en direct : détruit l'ancienne UI AVANT de ré-appliquer la feuille de style
        (évite de re-polir des centaines de widgets condamnés), puis reconstruit."""
        import shiboken6
        themes_mod.CURRENT_THEME = self.config.get("theme", "midnight")
        self.setUpdatesEnabled(False)
        try:
            old = self.centralWidget()
            if old:
                self.setCentralWidget(QWidget())
                shiboken6.delete(old)
            QApplication.instance().setStyleSheet(build_stylesheet(themes_mod.CURRENT_THEME))
            self._rebuild_ui(destroy_old=False)
        finally:
            self.setUpdatesEnabled(True)

    def _rebuild_ui(self, destroy_old: bool = True):
        """Reconstruit toute l'interface sans toucher au manager."""
        old = self.centralWidget() if destroy_old else None
        self._build_ui()
        if old:
            old.deleteLater()
        if self._float_win:
            was_visible = self._float_win.isVisible()
            self._float_win.close()
            self._float_win.deleteLater()
            self._float_win = FloatWindow(self.manager, self.config)
            if was_visible:
                self._float_win.show()
        if self._tray:
            self._tray.setIcon(self._tray_icon())

    # ── Raccourcis ───────────────────────────────────────────────

    def _setup_shortcuts(self):
        for i, (pid, _, _) in enumerate(_NAV, 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=partial(self._navigate, pid))
        QShortcut(QKeySequence("F5"), self, activated=self._refresh_current)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self._on_exit)

    def _refresh_current(self):
        page = self._stack.currentWidget()
        if hasattr(page, "refresh"):
            page.refresh()

    # ── Barre des tâches ─────────────────────────────────────────

    def _tray_icon(self) -> QIcon:
        pix = QPixmap(32, 32)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QBrush(QColor(T("accent"))))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(2, 2, 28, 28)
        p.setPen(QPen(QColor("white"), 2))
        p.drawText(QRect(0, 0, 32, 32), Qt.AlignmentFlag.AlignCenter, "⬇")
        p.end()
        return QIcon(pix)

    def _setup_tray(self):
        want = self.config.get("system_tray_enabled", True) and QSystemTrayIcon.isSystemTrayAvailable()
        if not want:
            if self._tray:
                self._tray.hide()
                self._tray.deleteLater()
                self._tray = None
            return
        if self._tray:
            return
        tray = QSystemTrayIcon(self)
        tray.setIcon(self._tray_icon())
        menu = QMenu()
        menu.addAction("Afficher PyDM", self._show_window)
        menu.addAction("Téléchargements", lambda: (self._show_window(), self._navigate("downloads")))
        menu.addAction("YouTube", lambda: (self._show_window(), self._navigate("youtube")))
        menu.addSeparator()
        menu.addAction("Tout mettre en pause", self.manager.pause_all)
        menu.addAction("Tout reprendre", self.manager.resume_all)
        menu.addSeparator()
        menu.addAction("Dashboard web", self._open_dashboard)
        menu.addSeparator()
        menu.addAction("Quitter", self._on_exit)
        tray.setContextMenu(menu)
        self._tray_menu = menu
        tray.activated.connect(lambda r: self._show_window()
                               if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        self._tray = tray

    def _show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _notify(self, title: str, msg: str):
        if self._tray and self.config.get("desktop_notifications", True):
            self._tray.showMessage(title, msg, QSystemTrayIcon.MessageIcon.Information, 4000)

    # ── Fenêtre flottante ────────────────────────────────────────

    def _setup_float(self):
        self._float_win = FloatWindow(self.manager, self.config)
        if self.config.get("float_window_visible", True):
            self._float_win.show()

    def _toggle_float(self):
        if self._float_win.isVisible():
            self._float_win.hide()
            self.config.set("float_window_visible", False)
        else:
            self._float_win.show()
            self._float_win.raise_()
            self.config.set("float_window_visible", True)

    # ── Services ─────────────────────────────────────────────────

    def _start_intercept(self):
        if self.intercept_server:
            self.intercept_server.stop()
            self.intercept_server = None
        if self.config.get("browser_intercept_enabled", True):
            self.intercept_server = BrowserInterceptServer(
                self.config, lambda url, extra: self._intercepted.emit(url, extra),
                self.manager.get_statistics)
            self.intercept_server.start()

    def _start_dashboard(self):
        if self.web_dashboard:
            self.web_dashboard.stop()
            self.web_dashboard = None
        if self.config.get("web_dashboard_enabled", True):
            self.web_dashboard = WebDashboard(self.config, self.manager)
            self.web_dashboard.start()

    def _start_services(self):
        self._start_intercept()
        self._start_dashboard()

    def _on_url_intercepted(self, url: str, extra: dict):
        if not is_valid_url(url):
            return
        opts = {}
        if extra.get("referer"):
            opts["referer"] = extra["referer"]
        q = extra.get("quality")
        audio = bool(extra.get("audio"))
        try:
            _, created = self.manager.add_download_ex(
                url, filename=extra.get("filename", ""), options=opts,
                **({"quality": q} if q else {}), **({"extract_audio": True} if audio else {}))
        except ValueError:
            return
        self._notify("PyDM Ultimate", ("Ajouté : " if created else "Déjà présent : ") + url[:70])
        self.statusBar().showMessage(f"🔗 Reçu du navigateur : {url[:70]}", 4000)

    # ── Application des paramètres ───────────────────────────────

    def _on_settings_changed(self, changed: set):
        if "theme" in changed:
            self._apply_theme()
        if changed & _INTERCEPT_KEYS:
            self._start_intercept()
        if changed & _DASH_KEYS:
            self._start_dashboard()
        if changed & {"system_tray_enabled"}:
            self._setup_tray()
        if "float_window_visible" in changed:
            self._float_win.setVisible(bool(self.config.get("float_window_visible", True)))
        if changed & _YT_KEYS and "youtube" in self._pages:
            self._pages["youtube"].reload_options()
        if changed & {"max_concurrent_downloads"}:
            self.manager._wake.set()
        if "extension" in self._pages:
            self._pages["extension"].refresh()
        self._update_service_status()
        self.statusBar().showMessage("✅ Paramètres appliqués", 4000)

    # ── Événements du manager ────────────────────────────────────

    def _on_manager_event(self, event: str, did):
        if event == "completed":
            it = self.manager.get_download(did)
            if it:
                self._notify("✅ Téléchargement terminé", it.filename)
        elif event in ("removed", "deleted"):
            self._notified_fail.discard(did)
        elif event == "status":
            it = self.manager.get_download(did)
            if not it:
                return
            if it.status == DownloadStatus.FAILED and did not in self._notified_fail \
                    and it.next_retry_at <= 0:
                self._notified_fail.add(did)
                self._notify("❌ Échec du téléchargement", f"{it.filename}\n{it.error_message}")
            elif it.status != DownloadStatus.FAILED:
                self._notified_fail.discard(did)

    # ── Presse-papiers (bandeau non bloquant) ────────────────────

    def _check_clipboard(self):
        if not self.config.get("clipboard_monitoring", True) or not self.isVisible():
            return
        try:
            urls = extract_urls(QGuiApplication.clipboard().text())
        except Exception:
            return
        if len(urls) != 1:
            return
        url = urls[0]
        if url in self._clip_seen or self.manager.find_duplicate(url):
            return
        self._clip_seen.add(url)
        self._clip_url = url
        self._clip_lbl.setText(f"🔗 URL détectée dans le presse-papiers : {url[:90]}{'…' if len(url) > 90 else ''}")
        self._clip_banner.show()

    def _clip_accept(self):
        if self._clip_url:
            self._pages["downloads"].add_urls([self._clip_url])
        self._clip_dismiss()

    def _clip_dismiss(self):
        self._clip_banner.hide()
        self._clip_url = ""

    # ── Périodique ───────────────────────────────────────────────

    def _update_sidebar(self):
        s = self.manager.get_statistics()
        pct = int(s.get("active_progress", 0))
        self._global_progress.setValue(pct)
        active, speed = s["active"], s["total_speed"]
        self._global_prog_lbl.setText(f"{pct}% — ⚡ {format_speed(speed)}" if active else "Aucun téléchargement actif")
        self.sidebar_stats_lbl.setText(
            f"📊 Total : {s['total']}\n⬇ Actifs : {s['active']}   ⏳ File : {s['queued']}\n"
            f"✅ Terminés : {s['completed']}\n❌ Échoués : {s['failed']}")
        self._update_service_status()
        if self._tray:
            self._tray.setToolTip(f"PyDM Ultimate v{APP_VERSION} — {active} actif(s) | {format_speed(speed)}")

    def _update_service_status(self):
        lines = []
        for srv, label, key, en in ((self.intercept_server, "🔗 Interception", "browser_intercept_port", "browser_intercept_enabled"),
                                    (self.web_dashboard, "🌐 Dashboard", "web_dashboard_port", "web_dashboard_enabled")):
            if not self.config.get(en, True):
                continue
            if srv and srv.running:
                lines.append(f"{label} :{self.config.get(key)}")
            else:
                lines.append(f"⚠ {label} : {getattr(srv, 'last_error', '') or 'arrêté'}")
        if self._tray:
            lines.append("🔔 Icône système")
        if self.config.get("auto_retry_failed"):
            lines.append(f"🔄 Auto-retry ×{self.config.get('auto_retry_max', 3)}")
        if self.config.get("speed_limit_enabled"):
            lines.append(f"🐢 Limite {self.config.get('speed_limit_kbps')} Ko/s")
        self.service_status_lbl.setText("\n".join(lines) if lines else "Aucun service")

    # ── Actions ──────────────────────────────────────────────────

    def _open_dashboard(self):
        if not (self.web_dashboard and self.web_dashboard.running):
            QMessageBox.information(
                self, "Tableau de bord indisponible",
                "Le tableau de bord n'est pas démarré.\n"
                "Activez-le dans Paramètres → Services intégrés (ou changez le port s'il est occupé).")
            return
        webbrowser.open(self.web_dashboard.url())

    def _on_exit(self):
        s = self.manager.get_statistics()
        if s["active"] > 0:
            r = QMessageBox.question(
                self, "Quitter",
                f"{s['active']} téléchargement(s) actif(s).\nIls seront mis en pause et reprendront au prochain lancement.\nQuitter ?")
            if r != QMessageBox.StandardButton.Yes:
                return
        self._shutdown()
        QApplication.quit()

    def _shutdown(self):
        if self._down:
            return
        self._down = True
        try:
            self.config.set("window_geometry", base64.b64encode(bytes(self.saveGeometry())).decode())
        except Exception:
            pass
        for srv in (self.intercept_server, self.web_dashboard):
            if srv:
                try:
                    srv.stop()
                except Exception as e:
                    logger.warning(f"Arrêt service: {e}")
        self.manager.shutdown()
        if self._tray:
            self._tray.hide()
        if self._float_win:
            self._float_win.close()

    def closeEvent(self, event):
        if (self.config.get("minimize_to_tray", True) and self._tray and not self._down):
            event.ignore()
            self.hide()
            self._notify("PyDM Ultimate", "Fonctionne en arrière-plan (clic sur l'icône pour rouvrir).")
        else:
            self._shutdown()
            event.accept()
            QApplication.quit()
