"""Fenêtre principale (shell) — barre latérale, pages, notifications, services.

La logique métier reste dans `DownloadManager` et les services ; ce module ne
fait que composer l'interface : navigation, bandeau presse-papiers, toasts,
barre d'état, glisser-déposer, raccourcis et application à chaud des réglages.
"""

import base64
import logging
import webbrowser
from functools import partial
from typing import Optional

from PySide6.QtCore import QByteArray, Qt, QTimer, Signal
from PySide6.QtGui import (
    QDragEnterEvent, QDropEvent, QGuiApplication, QIcon, QKeySequence, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow,
    QMenu, QMessageBox, QProgressBar, QStackedWidget, QSystemTrayIcon, QVBoxLayout,
    QWidget,
)

import theme as theme_mod
from config import ConfigManager
from constants import APP_NAME, APP_VERSION
from managers.download_manager import DownloadManager
from models import DownloadStatus
from services.browser_intercept import BrowserInterceptServer
from services.web_dashboard import WebDashboard
from theme import (DURATION, HEIGHT, LAYOUT, SPACE, T, animate, app_icon,
                   build_stylesheet, clear_icon_cache, icon, shadow)
from ui.components import (Chip, ToastCenter, button, icon_button, nav_item,
                           section_label, service_row)
from ui.views.downloads import DownloadsPage
from ui.views.extension import ExtensionPage
from ui.views.float_window import FloatWindow
from ui.views.history import HistoryPage
from ui.views.settings import SettingsPage
from ui.views.social import SocialMediaPage
from ui.components.dropzone import urls_from_mime
from ui.views.youtube import YouTubePage
from utils import extract_urls, format_speed, is_valid_url

logger = logging.getLogger("PyDM_Ultimate")

_NAV = [
    ("downloads", "Téléchargements", "download", "Ctrl+1"),
    ("youtube",   "YouTube",         "play",     "Ctrl+2"),
    ("social",    "Réseaux sociaux", "globe",    "Ctrl+3"),
    ("extension", "Extension",       "puzzle",   "Ctrl+4"),
    ("history",   "Historique",      "clock",    "Ctrl+5"),
    ("settings",  "Paramètres",      "gear",     "Ctrl+6"),
]
_SHORTCUTS = [
    ("Ctrl+1 … Ctrl+6", "Changer de page"),
    ("Ctrl+N", "Coller et ajouter une URL (page Téléchargements)"),
    ("Entrée", "Ajouter l'URL saisie"),
    ("F5", "Rafraîchir la page courante"),
    ("F1", "Afficher cette aide"),
    ("Ctrl+Q", "Quitter"),
]
SIDEBAR_WIDE = LAYOUT["sidebar"]
SIDEBAR_NARROW = LAYOUT["sidebar_collapsed"]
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
        theme_mod.CURRENT_THEME = self.config.get("theme", "midnight")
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
        self._sidebar_width = (SIDEBAR_NARROW if self.config.get("sidebar_narrow", False)
                               else SIDEBAR_WIDE)
        self._toasts = None

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setMinimumSize(LAYOUT["min_w"], LAYOUT["min_h"])
        self.resize(LAYOUT["window_w"], LAYOUT["window_h"])
        self.setAcceptDrops(True)
        geo = self.config.get("window_geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray(base64.b64decode(geo)))
            except Exception:
                pass

        self._intercepted.connect(self._on_url_intercepted)
        # Comme dans l'application réelle (main.py), la feuille de style est
        # posée avant la construction : instancier MainWindow seul (tests,
        # aperçus) suffit à obtenir l'interface complète.
        app = QApplication.instance()
        if app is not None and not app.styleSheet():
            app.setStyleSheet(build_stylesheet(theme_mod.CURRENT_THEME))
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
        """Coquille : barre du haut (64) + barre latérale (240/64) + contenu.

        Le contenu est centré sur une largeur maximale de 1200 px : au-delà, les
        lignes de texte deviendraient trop longues pour être lues confortablement.
        """
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._build_clip_banner(outer)
        outer.addWidget(self._build_topbar())

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._build_sidebar())

        self._stack = QStackedWidget()
        self._stack.setObjectName("content")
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
        if hasattr(self._pages["downloads"], "notify"):
            self._pages["downloads"].notify.connect(self._toast)

        # Colonne de contenu : largeur plafonnée à 1200 px puis centrée.
        holder = QWidget()
        holder.setObjectName("content")
        holder.setMaximumWidth(LAYOUT["max_width"])
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        hl.addWidget(self._stack)

        centre = QWidget()
        centre.setObjectName("content")
        cl = QHBoxLayout(centre)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addStretch(1)
        cl.addWidget(holder, 1000)
        cl.addStretch(1)
        row.addWidget(centre, 1)
        outer.addLayout(row, 1)
        self.setCentralWidget(central)

        self._toasts = ToastCenter(self)
        self._toasts.hide()
        self.statusBar().showMessage(f"Prêt · {APP_NAME} v{APP_VERSION}")
        self._navigate(self._current_page)

    # ── Barre du haut ────────────────────────────────────────────

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topbar")
        bar.setFixedHeight(LAYOUT["topbar"])
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(SPACE["lg"], 0, SPACE["lg"], 0)
        lay.setSpacing(SPACE["md"])

        badge = QLabel()
        badge.setObjectName("logo_badge")
        badge.setFixedSize(32, 32)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icon("download", T("accent_text"), 18).pixmap(18, 18))
        self._logo_badge = badge
        lay.addWidget(badge)

        title = QLabel(APP_NAME)
        title.setObjectName("logo_title")
        lay.addWidget(title)
        version = Chip(f"v{APP_VERSION}")
        lay.addWidget(version)
        self._logo_title = title
        self._logo_sub = version
        lay.addStretch(1)

        self._float_btn = icon_button("window", self._toggle_float,
                                      tip="Mini-fenêtre de suivi (Ctrl+M)")
        lay.addWidget(self._float_btn)
        self._dash_btn = icon_button("globe", self._open_dashboard,
                                     tip="Ouvrir le tableau de bord web")
        lay.addWidget(self._dash_btn)
        self._help_btn = icon_button("inbox", self._show_shortcuts,
                                     tip="Aide et raccourcis clavier (F1)")
        self._help_btn.setIcon(icon("list", T("text2"), HEIGHT["icon"]))
        lay.addWidget(self._help_btn)
        self._collapse_btn = icon_button("chevron-left", self._toggle_sidebar,
                                         tip="Réduire la barre latérale")
        lay.addWidget(self._collapse_btn)
        lay.addWidget(icon_button("power", self._on_exit, tip="Quitter (Ctrl+Q)",
                                  color=T("error")))
        self._topbar = bar
        return bar

    # ── Bandeau presse-papiers ───────────────────────────────────

    def _build_clip_banner(self, outer):
        self._clip_banner = QFrame()
        self._clip_banner.setObjectName("card")
        bl = QHBoxLayout(self._clip_banner)
        bl.setContentsMargins(LAYOUT["page"], SPACE["md"], LAYOUT["page"], SPACE["md"])
        bl.setSpacing(SPACE["md"])
        glyph = QLabel()
        glyph.setPixmap(icon("link", T("info"), HEIGHT["icon"]).pixmap(
            HEIGHT["icon"], HEIGHT["icon"]))
        bl.addWidget(glyph)
        self._clip_lbl = QLabel()
        self._clip_lbl.setObjectName("label_body")
        bl.addWidget(self._clip_lbl, 1)
        # Texte conservé tel quel : l'API de test s'appuie dessus.
        bl.addWidget(button("Télécharger", "primary", self._clip_accept,
                            icon_name="download"))
        bl.addWidget(button("Ignorer", "secondary", self._clip_dismiss))
        self._clip_banner.setVisible(False)
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(16, 8, 16, 0)
        wl.addWidget(self._clip_banner)
        self._clip_wrap = wrap
        wrap.setVisible(False)
        outer.addWidget(wrap)

    # ── Barre latérale ───────────────────────────────────────────

    def _build_sidebar(self) -> QFrame:
        sb = QFrame()
        sb.setObjectName("sidebar")
        sb.setFixedWidth(self._sidebar_width)
        lay = QVBoxLayout(sb)
        lay.setContentsMargins(SPACE["md"], SPACE["lg"], SPACE["md"], SPACE["lg"])
        lay.setSpacing(SPACE["xs"])
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)

        self._nav_btns = {}
        self._nav_labels = {}
        for pid, label, glyph, key in _NAV:
            btn = nav_item(glyph, label, partial(self._navigate, pid),
                           tip=f"{label} ({key})")
            lay.addWidget(btn)
            self._nav_btns[pid] = btn
            self._nav_labels[pid] = (glyph, label)

        lay.addSpacing(SPACE["xl"])
        self._service_section = section_label("État des services", caption=True)
        lay.addWidget(self._service_section)
        self._service_rows = {}
        for key, label in (("intercept", "Interception"), ("dashboard", "Dashboard"),
                           ("tray", "Icône système"), ("retry", "Auto-retry"),
                           ("limit", "Limite de vitesse")):
            row = service_row(label, "off")
            lay.addWidget(row)
            self._service_rows[key] = row

        lay.addSpacing(SPACE["xl"])
        self._progress_section = section_label("Progression", caption=True)
        lay.addWidget(self._progress_section)
        self._global_progress = QProgressBar()
        self._global_progress.setRange(0, 100)
        self._global_progress.setFixedHeight(6)
        self._global_progress.setTextVisible(False)
        self._global_progress.setObjectName("progress_thin")
        lay.addWidget(self._global_progress)
        lay.addSpacing(SPACE["xs"])
        self._global_prog_lbl = QLabel("Aucun téléchargement actif")
        self._global_prog_lbl.setObjectName("label_meta")
        lay.addWidget(self._global_prog_lbl)
        self.sidebar_stats_lbl = QLabel()
        self.sidebar_stats_lbl.setObjectName("label_meta")
        self.sidebar_stats_lbl.setWordWrap(True)
        lay.addWidget(self.sidebar_stats_lbl)

        lay.addStretch(1)
        self._sidebar = sb
        self._apply_sidebar_state()
        return sb

    def _apply_sidebar_state(self):
        """Replie/déplie la barre : largeur animée, icônes conservées.

        En mode replié tout ce qui n'a pas de sens sans texte disparaît
        (pastilles de service, progression, compteurs) : la colonne reste une
        barre d'icônes de 64 px, sans résidu visuel.
        """
        narrow = self._sidebar_width == SIDEBAR_NARROW
        shortcuts = {pid: key for pid, _, _, key in _NAV}
        for pid, btn in self._nav_btns.items():
            _, label = self._nav_labels[pid]
            btn.setText("" if narrow else label)
            btn.setToolTip(f"{label} ({shortcuts[pid]})")
        for w in (self._service_section, self._progress_section,
                  self.sidebar_stats_lbl, self._global_prog_lbl,
                  self._global_progress):
            w.setVisible(not narrow)
        for row in self._service_rows.values():
            row.setVisible(not narrow)
        if self._sidebar.isVisible():
            current = self._sidebar.width()
            for prop in (b"minimumWidth", b"maximumWidth"):
                animate(self._sidebar, prop, current, self._sidebar_width,
                        DURATION["fast"])
        else:
            self._sidebar.setFixedWidth(self._sidebar_width)
        self._collapse_btn.setToolTip("Déplier la barre latérale" if narrow
                                      else "Réduire la barre latérale")
        self._collapse_btn.setIcon(
            icon("chevron-right" if narrow else "chevron-left", T("text2"),
                 HEIGHT["icon"]))

    def _toggle_sidebar(self):
        self._sidebar_width = SIDEBAR_NARROW if self._sidebar_width == SIDEBAR_WIDE \
            else SIDEBAR_WIDE
        self.config.set("sidebar_narrow", self._sidebar_width == SIDEBAR_NARROW)
        self._apply_sidebar_state()

    # ── Notifications (toasts) ──────────────────────────────────

    def _toast(self, kind: str, message: str, title: str = "") -> None:
        titles = {"success": "Terminé", "error": "Échec", "warning": "Attention",
                  "info": "Information"}
        center = getattr(self, "_toasts", None)
        if center is None:
            return
        center.notify(title or titles.get(kind, "Information"), message, kind)

    def _show_shortcuts(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Aide et raccourcis")
        dlg.setObjectName("shortcut_overlay")
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        body = QFrame()
        body.setObjectName("dialog_body")
        shadow(body)
        inner = QVBoxLayout(body)
        inner.setContentsMargins(LAYOUT["page"], LAYOUT["card_pad"],
                                 LAYOUT["page"], LAYOUT["card_pad"])
        inner.setSpacing(SPACE["md"])
        lay.addWidget(body)
        title = QLabel("Raccourcis clavier")
        title.setObjectName("page_title")
        inner.addWidget(title)
        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACE["lg"])
        grid.setVerticalSpacing(SPACE["sm"])
        for row, (keys, desc) in enumerate(_SHORTCUTS):
            key_lbl = QLabel(keys)
            key_lbl.setObjectName("shortcut_key")
            key_lbl.setSizePolicy(key_lbl.sizePolicy().horizontalPolicy().Maximum,
                                  key_lbl.sizePolicy().verticalPolicy())
            desc_lbl = QLabel(desc)
            desc_lbl.setObjectName("label_body")
            grid.addWidget(key_lbl, row, 0)
            grid.addWidget(desc_lbl, row, 1)
        inner.addLayout(grid)
        inner.addSpacing(SPACE["sm"])
        close = button("Fermer", "primary", dlg.accept)
        inner.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def _navigate(self, page_id: str):
        if page_id not in self._pages:
            return
        self._current_page = page_id
        self._stack.setCurrentWidget(self._pages[page_id])
        page = self._pages[page_id]
        page.setFocus(Qt.FocusReason.OtherFocusReason)
        if page_id == "history":
            page.refresh()
        elif page_id == "extension":
            page.refresh()
        for pid, btn in self._nav_btns.items():
            active = pid == page_id
            btn.setObjectName("nav_item_active" if active else "nav_item")
            glyph = self._nav_labels[pid][0]
            btn.setIcon(icon(glyph, T("text0") if active else T("text2"),
                             HEIGHT["icon"]))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _apply_theme(self):
        """Thème en direct : détruit l'ancienne UI AVANT de ré-appliquer la feuille de style
        (évite de re-polir des centaines de widgets condamnés), puis reconstruit."""
        import shiboken6
        theme_mod.CURRENT_THEME = self.config.get("theme", "midnight")
        clear_icon_cache()               # les glyphes sont teintés par le thème
        self.setUpdatesEnabled(False)
        try:
            old = self.centralWidget()
            if old:
                self.setCentralWidget(QWidget())
                shiboken6.delete(old)
            QApplication.instance().setStyleSheet(build_stylesheet(theme_mod.CURRENT_THEME))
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._toasts is not None:
            self._toasts.relayout()

    # ── Raccourcis ───────────────────────────────────────────────

    def _setup_shortcuts(self):
        for i, (pid, _, _, _) in enumerate(_NAV, 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=partial(self._navigate, pid))
        QShortcut(QKeySequence("F5"), self, activated=self._refresh_current)
        QShortcut(QKeySequence("F1"), self, activated=self._show_shortcuts)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self._on_exit)

    def _refresh_current(self):
        page = self._stack.currentWidget()
        if hasattr(page, "refresh"):
            page.refresh()

    # ── Barre des tâches ─────────────────────────────────────────

    def _tray_icon(self) -> QIcon:
        return app_icon(64)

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
        """Notification : toast interne + (si activé) notification système."""
        kind = "error" if "échec" in title.lower() or "erreur" in title.lower() else \
            "success" if "terminé" in title.lower() else "info"
        self._toast(kind, msg, title)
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
        self.statusBar().showMessage(f"Reçu du navigateur : {url[:70]}", 4000)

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
        self._toast("success", "Les réglages ont été enregistrés et appliqués.")
        self.statusBar().showMessage("Paramètres appliqués", 4000)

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
        self._clip_lbl.setText(f"URL détectée dans le presse-papiers : "
                               f"{url[:90]}{'…' if len(url) > 90 else ''}")
        self._clip_banner.setVisible(True)
        self._clip_wrap.setVisible(True)

    def _clip_accept(self):
        if self._clip_url:
            self._pages["downloads"].add_urls([self._clip_url])
        self._clip_dismiss()

    def _clip_dismiss(self):
        self._clip_banner.setVisible(False)
        if hasattr(self, "_clip_wrap"):
            self._clip_wrap.setVisible(False)
        self._clip_url = ""

    # ── Périodique ───────────────────────────────────────────────

    def _update_sidebar(self):
        s = self.manager.get_statistics()
        pct = int(s.get("active_progress", 0))
        self._global_progress.setValue(pct)
        active, speed = s["active"], s["total_speed"]
        self._global_prog_lbl.setText(
            f"{pct}% · {format_speed(speed)}" if active else "Aucun téléchargement actif")
        self.sidebar_stats_lbl.setText(
            f"{s['total']} au total · {s['active']} actif(s)\n"
            f"{s['queued']} en file · {s['completed']} terminé(s) · "
            f"{s['failed']} échec(s)")
        self._update_service_status()
        if self._tray:
            self._tray.setToolTip(f"PyDM Ultimate v{APP_VERSION} — {active} actif(s) | {format_speed(speed)}")

    def _update_service_status(self):
        """Pastilles d'état : vert = actif, jaune = dégradé, gris = arrêté."""
        rows = getattr(self, "_service_rows", None)
        if not rows:
            return
        for key, srv, enabled_key, port_key, label in (
                ("intercept", self.intercept_server, "browser_intercept_enabled",
                 "browser_intercept_port", "Interception"),
                ("dashboard", self.web_dashboard, "web_dashboard_enabled",
                 "web_dashboard_port", "Dashboard")):
            enabled = self.config.get(enabled_key, True)
            running = bool(srv and srv.running)
            if not enabled:
                rows[key].set_state("off", f"{label} — désactivé")
            elif running:
                rows[key].set_state("on", f"{label} :{self.config.get(port_key)}")
            else:
                err = (getattr(srv, "last_error", "") or "arrêté") if srv else "arrêté"
                rows[key].set_state("warn", f"{label} — {err[:28]}")
        rows["tray"].set_state("on" if self._tray else "off",
                               "Icône système" if self._tray else "Icône système — non disponible")
        if self.config.get("auto_retry_failed"):
            rows["retry"].set_state("on", f"Auto-retry ×{self.config.get('auto_retry_max', 3)}")
        else:
            rows["retry"].set_state("off", "Auto-retry — désactivé")
        if self.config.get("speed_limit_enabled"):
            rows["limit"].set_state("on", f"Limite {self.config.get('speed_limit_kbps')} Ko/s")
        else:
            rows["limit"].set_state("off", "Limite de vitesse — inactive")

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
