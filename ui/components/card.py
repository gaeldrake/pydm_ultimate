"""Carte de téléchargement : une ligne dense, hiérarchisée, sans style en ligne.

API conservée à l'identique (les tests d'interface s'appuient dessus) :
`item`, `name_lbl`, `status_badge`, `progress_bar`, `size_lbl`, `speed_lbl`,
`eta_lbl`, `pause_btn`, `resume_btn`, `file_btn`, `folder_btn`, `del_btn`,
`msg_lbl`, `update_display()` et les six signaux `*_requested`.
"""
import os
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu,
                               QProgressBar, QSizePolicy, QVBoxLayout)

from models import DownloadItem, DownloadStatus, DownloadType
from theme import HEIGHT, LAYOUT, SPACE, T, icon
from ui.components.badges import StatusPill, status_pill_name
from ui.components.buttons import button

_CATEGORY_GLYPH = {
    "Video": "film", "Audio": "music", "Image": "window",
    "Archive": "inbox", "Document": "list", "Program": "gear", "Other": "download",
}


def category_glyph(category: str) -> str:
    return _CATEGORY_GLYPH.get(category, "download")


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
        self.setObjectName("download_card")
        self.setMinimumHeight(HEIGHT["row"] * 2)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self._last_pill = ""
        self._build_ui()

    # ── Construction ────────────────────────────────────────────────
    def _build_ui(self):
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(SPACE['md'])

        self.icon_lbl = QLabel()
        self.icon_lbl.setObjectName("chip")
        self.icon_lbl.setFixedSize(36, 36)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.icon_lbl, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(LAYOUT['label_gap'])

        top = QHBoxLayout()
        top.setSpacing(SPACE['sm'])
        self.name_lbl = QLabel()
        self.name_lbl.setObjectName("label_title")
        self.name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.name_lbl, 1)
        self.status_badge = StatusPill(self.item.status)
        top.addWidget(self.status_badge, 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("progress_hero")
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        col.addWidget(self.progress_bar)

        meta = QHBoxLayout()
        meta.setSpacing(SPACE['sm'] + 2)
        self.size_lbl = QLabel()
        self.size_lbl.setObjectName("label_mono")
        self.speed_lbl = QLabel()
        self.speed_lbl.setObjectName("label_mono")
        self.eta_lbl = QLabel()
        self.eta_lbl.setObjectName("label_mono")
        meta.addWidget(self.size_lbl)
        meta.addWidget(self.speed_lbl)
        meta.addWidget(self.eta_lbl)
        meta.addStretch(1)

        self.pause_btn = button("Pause", "card", tip="Mettre en pause")
        self.resume_btn = button("Reprendre", "card", tip="Reprendre / Réessayer")
        self.file_btn = button("Ouvrir", "card", tip="Ouvrir le fichier",
                               icon_name="external")
        self.folder_btn = button("Dossier", "card", tip="Ouvrir le dossier",
                                 icon_name="folder")
        self.del_btn = button("Retirer", "card_danger", tip="Retirer de la liste",
                              icon_name="x")
        for b in (self.pause_btn, self.resume_btn, self.file_btn,
                  self.folder_btn, self.del_btn):
            meta.addWidget(b)
        col.addLayout(meta)

        self.msg_lbl = QLabel()
        self.msg_lbl.setObjectName("msg_error")
        self.msg_lbl.setWordWrap(True)
        self.msg_lbl.setVisible(False)
        col.addWidget(self.msg_lbl)

        row.addLayout(col, 1)

        self.pause_btn.clicked.connect(lambda: self.pause_requested.emit(self.item.id))
        self.resume_btn.clicked.connect(lambda: self.resume_requested.emit(self.item.id))
        self.file_btn.clicked.connect(lambda: self.open_file_requested.emit(self.item.id))
        self.folder_btn.clicked.connect(lambda: self.open_folder_requested.emit(self.item.id))
        self.del_btn.clicked.connect(lambda: self.remove_requested.emit(self.item.id))

        for b in (self.pause_btn, self.resume_btn, self.file_btn,
                  self.folder_btn, self.del_btn):
            b.setFixedHeight(26)
        self.update_display()

    # ── Interactions ────────────────────────────────────────────────
    def mouseDoubleClickEvent(self, e):
        if self.item.status == DownloadStatus.COMPLETED:
            self.open_file_requested.emit(self.item.id)

    def _menu(self, pos):
        it = self.item
        m = QMenu(self)
        is_file = bool(it.save_path) and os.path.isfile(it.save_path)
        if it.status == DownloadStatus.COMPLETED and is_file:
            m.addAction(icon("external", T("text2"), 16), "Ouvrir le fichier",
                        lambda: self.open_file_requested.emit(it.id))
        m.addAction(icon("folder", T("text2"), 16), "Ouvrir le dossier",
                    lambda: self.open_folder_requested.emit(it.id))
        m.addAction(icon("copy", T("text2"), 16), "Copier l'URL",
                    lambda: QApplication.clipboard().setText(it.url))
        m.addSeparator()
        if it.is_active or it.status == DownloadStatus.QUEUED:
            m.addAction(icon("pause", T("text2"), 16), "Mettre en pause",
                        lambda: self.pause_requested.emit(it.id))
        if it.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED):
            m.addAction(icon("refresh", T("text2"), 16), "Reprendre / Réessayer",
                        lambda: self.resume_requested.emit(it.id))
        m.addAction(icon("x", T("error"), 16), "Retirer de la liste",
                    lambda: self.remove_requested.emit(it.id))
        if it.status == DownloadStatus.COMPLETED and is_file:
            m.addAction(icon("trash", T("error"), 16), "Retirer et supprimer le fichier",
                        lambda: self.delete_file_requested.emit(it.id))
        m.exec(self.mapToGlobal(pos))

    # ── Affichage ───────────────────────────────────────────────────
    def _set_progress_state(self, status: DownloadStatus):
        name = {
            DownloadStatus.COMPLETED: "progress_success",
            DownloadStatus.PAUSED:    "progress_warning",
            DownloadStatus.FAILED:    "progress_error",
            DownloadStatus.DOWNLOADING: "progress_info",
        }.get(status, "progress_hero")
        if self.progress_bar.objectName() != name:
            self.progress_bar.setObjectName(name)
            self.progress_bar.style().unpolish(self.progress_bar)
            self.progress_bar.style().polish(self.progress_bar)

    def update_display(self):
        it = self.item
        if self.icon_lbl.property("glyph") != category_glyph(it.category):
            self.icon_lbl.setProperty("glyph", category_glyph(it.category))
            self.icon_lbl.setPixmap(
                icon(category_glyph(it.category), T("accent"), 20).pixmap(20, 20))

        title = it.video_title if (it.download_type == DownloadType.VIDEO and it.video_title
                                   and it.status != DownloadStatus.COMPLETED) else None
        name = title or it.filename or it.url
        self.name_lbl.setText(name)
        self.name_lbl.setToolTip(f"{name}\n{it.url}")

        pill = status_pill_name(it.status)
        if pill != self._last_pill:
            self.status_badge.set_status(it.status)
            self._last_pill = pill
        self._set_progress_state(it.status)

        indeterminate = it.status in (DownloadStatus.EXTRACTING, DownloadStatus.MERGING) or \
            (it.is_active and it.total_size <= 0 and it.downloaded_size <= 0)
        if indeterminate:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(int(100 if it.status == DownloadStatus.COMPLETED
                                           else it.progress))

        if it.total_size > 0:
            self.size_lbl.setText(
                f"{_fmt(it.downloaded_size)} / {_fmt(it.total_size)} · {int(it.progress)}%")
        else:
            self.size_lbl.setText(_fmt(it.downloaded_size) if it.downloaded_size else "")

        active = it.status == DownloadStatus.DOWNLOADING
        self.speed_lbl.setText(_fmt_speed(it.speed) if active else "")
        self.eta_lbl.setText(f"reste {_fmt_eta(it.eta_seconds)}"
                             if active and it.eta_seconds else "")

        self.pause_btn.setVisible(it.is_active or it.status == DownloadStatus.QUEUED)
        self.resume_btn.setVisible(it.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED))
        is_file = it.status == DownloadStatus.COMPLETED and bool(it.save_path) \
            and os.path.isfile(it.save_path)
        # Une playlist terminée pointe un DOSSIER : « Ouvrir » n'a pas de sens.
        self.file_btn.setVisible(is_file)

        msg, kind = "", "msg_error"
        if it.status == DownloadStatus.FAILED:
            msg = f"⚠ {it.error_message or 'Échec'}"
            if it.next_retry_at > time.time():
                msg += f" — nouvelle tentative dans {int(it.next_retry_at - time.time()) + 1}s"
        elif it.status == DownloadStatus.COMPLETED and it.error_message:
            msg, kind = f"{it.error_message}", "msg_warning"
        self.msg_lbl.setVisible(bool(msg))
        if msg:
            if self.msg_lbl.objectName() != kind:
                self.msg_lbl.setObjectName(kind)
                self.msg_lbl.style().unpolish(self.msg_lbl)
                self.msg_lbl.style().polish(self.msg_lbl)
            self.msg_lbl.setText(msg)


# ── Formatage local (évite un import circulaire avec ui.widgets) ──────────
def _fmt(size) -> str:
    from utils import format_size
    return format_size(size)


def _fmt_speed(speed) -> str:
    from utils import format_speed
    return format_speed(speed)


def _fmt_eta(eta) -> str:
    from utils import format_eta
    return format_eta(eta)
