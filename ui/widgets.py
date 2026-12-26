"""
PyDM Ultimate v4.2 — Widgets partagés
"""

import os
import time

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QProgressBar,
    QPushButton, QSizePolicy, QVBoxLayout,
)

from constants import FILE_CATEGORIES
from models import DownloadItem, DownloadStatus, DownloadType
from themes import T, alpha
from utils import extract_urls, format_eta, format_size, format_speed


def make_btn(text, obj_name="btn_secondary", callback=None, parent=None, tip=""):
    btn = QPushButton(text, parent)
    btn.setObjectName(obj_name)
    btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    if tip:
        btn.setToolTip(tip)
    if callback:
        btn.clicked.connect(callback)
    return btn


# ── Ouverture de fichiers / dossiers ────────────────────────────

def item_folder(item: DownloadItem) -> str:
    if item.save_path and os.path.isdir(item.save_path):
        return item.save_path
    return item.folder or os.path.dirname(item.save_path or "")


def open_item_folder(item: DownloadItem) -> bool:
    folder = item_folder(item)
    if folder and os.path.isdir(folder):
        return QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
    return False


def open_item_file(item: DownloadItem) -> bool:
    if item.save_path and os.path.isfile(item.save_path):
        return QDesktopServices.openUrl(QUrl.fromLocalFile(item.save_path))
    return False


def _status_color(status: DownloadStatus) -> str:
    return {
        DownloadStatus.DOWNLOADING: T("info"),
        DownloadStatus.COMPLETED:   T("success"),
        DownloadStatus.PAUSED:      T("warning"),
        DownloadStatus.FAILED:      T("error"),
        DownloadStatus.QUEUED:      T("text2"),
        DownloadStatus.WAITING:     T("text2"),
        DownloadStatus.EXTRACTING:  T("playlist"),
        DownloadStatus.MERGING:     T("playlist"),
        DownloadStatus.CANCELLED:   T("text3"),
    }.get(status, T("text2"))


class StatusBadge(QLabel):
    def __init__(self, status: DownloadStatus = DownloadStatus.QUEUED, parent=None):
        super().__init__(parent)
        self.set_status(status)

    def set_status(self, status: DownloadStatus):
        color = _status_color(status)
        self.setText(status.display_name())
        self.setStyleSheet(
            f"color:{color}; background:{alpha(color, 0.13)}; border:1px solid {alpha(color, 0.33)};"
            f" border-radius:10px; padding:1px 10px; font-size:11px; font-weight:700;")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class DropZone(QLabel):
    """Zone de dépôt : accepte une ou plusieurs URLs (liens ou texte)."""
    urls_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pydm_dropzone")
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(52)
        self.setText("⬇  Glisser-déposer une ou plusieurs URLs ici")
        self._reset_style()

    def _active_style(self):
        self.setStyleSheet(
            f"QLabel {{ color:{T('accent')}; font-size:12px; font-weight:600;"
            f" background:{alpha(T('accent'), 0.1)}; border:2px dashed {T('accent')};"
            f" border-radius:10px; }}")

    def _reset_style(self):
        self.setStyleSheet(
            f"QLabel {{ color:{T('text3')}; font-size:12px; font-weight:600;"
            f" background:{T('bg3')}; border:2px dashed {T('border')};"
            f" border-radius:10px; }}")

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()
            self._active_style()

    def dragLeaveEvent(self, event):
        self._reset_style()

    def dropEvent(self, event: QDropEvent):
        self._reset_style()
        urls = urls_from_mime(event.mimeData())
        if urls:
            self.urls_dropped.emit(urls)
        event.acceptProposedAction()


def urls_from_mime(mime) -> list:
    text = "\n".join(u.toString() for u in mime.urls()) if mime.hasUrls() else ""
    if mime.hasText():
        text += "\n" + mime.text()
    return extract_urls(text)


class DownloadCard(QFrame):
    pause_requested       = Signal(str)
    resume_requested      = Signal(str)
    remove_requested      = Signal(str)
    open_folder_requested = Signal(str)
    open_file_requested   = Signal(str)
    delete_file_requested = Signal(str)

    def __init__(self, item: DownloadItem, parent=None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("card")
        self.setMinimumHeight(112)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self._last_style = ""
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(5)

        row1 = QHBoxLayout()
        icon = FILE_CATEGORIES.get(self.item.category, FILE_CATEGORIES["Other"])["icon"]
        self.icon_lbl = QLabel(icon)
        self.icon_lbl.setFixedWidth(24)
        row1.addWidget(self.icon_lbl)
        self.name_lbl = QLabel()
        self.name_lbl.setStyleSheet(f"color:{T('text0')}; font-weight:600;")
        self.name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row1.addWidget(self.name_lbl, 1)
        self.status_badge = StatusBadge(self.item.status)
        row1.addWidget(self.status_badge)
        layout.addLayout(row1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)

        row2 = QHBoxLayout()
        self.size_lbl = QLabel()
        self.size_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        row2.addWidget(self.size_lbl)
        row2.addStretch()
        self.speed_lbl = QLabel()
        self.speed_lbl.setStyleSheet(f"color:{T('info')}; font-size:11px;")
        row2.addWidget(self.speed_lbl)
        self.eta_lbl = QLabel()
        self.eta_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        row2.addWidget(self.eta_lbl)

        self.pause_btn = make_btn("⏸ Pause", tip="Mettre en pause")
        self.resume_btn = make_btn("▶ Reprendre", tip="Reprendre / Réessayer")
        self.file_btn = make_btn("📄 Ouvrir", tip="Ouvrir le fichier")
        self.folder_btn = make_btn("📂 Dossier", tip="Ouvrir le dossier")
        self.del_btn = make_btn("🗑 Retirer", "btn_danger", tip="Retirer de la liste")
        for b in (self.pause_btn, self.resume_btn, self.file_btn, self.folder_btn, self.del_btn):
            b.setFixedHeight(26)
            b.setStyleSheet("padding: 2px 10px; font-size: 11px;")
            row2.addWidget(b)
        self.pause_btn.clicked.connect(lambda: self.pause_requested.emit(self.item.id))
        self.resume_btn.clicked.connect(lambda: self.resume_requested.emit(self.item.id))
        self.file_btn.clicked.connect(lambda: self.open_file_requested.emit(self.item.id))
        self.folder_btn.clicked.connect(lambda: self.open_folder_requested.emit(self.item.id))
        self.del_btn.clicked.connect(lambda: self.remove_requested.emit(self.item.id))
        layout.addLayout(row2)

        self.msg_lbl = QLabel()
        self.msg_lbl.setWordWrap(True)
        self.msg_lbl.setVisible(False)
        layout.addWidget(self.msg_lbl)
        self.update_display()

    # ── Interactions ─────────────────────────────────────────────

    def mouseDoubleClickEvent(self, e):
        if self.item.status == DownloadStatus.COMPLETED:
            self.open_file_requested.emit(self.item.id)

    def _menu(self, pos):
        it = self.item
        m = QMenu(self)
        is_file = bool(it.save_path) and os.path.isfile(it.save_path)
        if it.status == DownloadStatus.COMPLETED and is_file:
            m.addAction("Ouvrir le fichier", lambda: self.open_file_requested.emit(it.id))
        m.addAction("Ouvrir le dossier", lambda: self.open_folder_requested.emit(it.id))
        m.addAction("Copier l'URL", lambda: QApplication.clipboard().setText(it.url))
        m.addSeparator()
        if it.is_active or it.status == DownloadStatus.QUEUED:
            m.addAction("Mettre en pause", lambda: self.pause_requested.emit(it.id))
        if it.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED):
            m.addAction("Reprendre / Réessayer", lambda: self.resume_requested.emit(it.id))
        m.addAction("Retirer de la liste", lambda: self.remove_requested.emit(it.id))
        if it.status == DownloadStatus.COMPLETED and is_file:
            m.addAction("Retirer et supprimer le fichier",
                        lambda: self.delete_file_requested.emit(it.id))
        m.exec(self.mapToGlobal(pos))

    # ── Affichage ────────────────────────────────────────────────

    def update_display(self):
        it = self.item
        title = it.video_title if (it.download_type == DownloadType.VIDEO and it.video_title
                                   and it.status != DownloadStatus.COMPLETED) else None
        name = title or it.filename or it.url
        self.name_lbl.setText(name)
        self.name_lbl.setToolTip(f"{name}\n{it.url}")
        self.status_badge.set_status(it.status)
        color = _status_color(it.status)

        indeterminate = it.status in (DownloadStatus.EXTRACTING, DownloadStatus.MERGING) or \
            (it.is_active and it.total_size <= 0 and it.downloaded_size <= 0)
        if indeterminate:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(int(100 if it.status == DownloadStatus.COMPLETED else it.progress))
        style = (f"QProgressBar{{background:{T('bg3')};border-radius:2px;border:none;}}"
                 f"QProgressBar::chunk{{background:{color};border-radius:2px;}}")
        if style != self._last_style:
            self.progress_bar.setStyleSheet(style)
            self._last_style = style

        if it.total_size > 0:
            self.size_lbl.setText(f"{format_size(it.downloaded_size)} / {format_size(it.total_size)} ({int(it.progress)}%)")
        else:
            self.size_lbl.setText(format_size(it.downloaded_size) if it.downloaded_size else "")

        active = it.status == DownloadStatus.DOWNLOADING
        self.speed_lbl.setText(f"⚡ {format_speed(it.speed)}" if active else "")
        self.eta_lbl.setText(f"⏱ {format_eta(it.eta_seconds)}" if active and it.eta_seconds else "")

        self.pause_btn.setVisible(it.is_active or it.status == DownloadStatus.QUEUED)
        self.resume_btn.setVisible(it.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED))
        # Une playlist terminée pointe un DOSSIER : « Ouvrir le fichier » n'a
        # pas de sens (et « supprimer le fichier » ne doit jamais viser un dir).
        self.file_btn.setVisible(it.status == DownloadStatus.COMPLETED
                                 and bool(it.save_path) and os.path.isfile(it.save_path))

        # Message : erreur / compte à rebours du retry / avertissement
        msg, col = "", T("error")
        if it.status == DownloadStatus.FAILED:
            msg = f"⚠ {it.error_message or 'Échec'}"
            if it.next_retry_at > time.time():
                msg += f" — nouvelle tentative dans {int(it.next_retry_at - time.time()) + 1}s"
        elif it.status == DownloadStatus.COMPLETED and it.error_message:
            msg, col = f"ℹ {it.error_message}", T("warning")
        self.msg_lbl.setVisible(bool(msg))
        if msg:
            self.msg_lbl.setText(msg)
            self.msg_lbl.setStyleSheet(f"color:{col}; font-size:11px;")
