"""Mini-fenêtre flottante : suivi compact des téléchargements actifs.

Aucun style en ligne : tout passe par les noms d'objet définis dans `themes`.
Les widgets exposés (`_rows`, `_url_edit`, `_quick_add`, `_empty_lbl`, `_bar`…)
gardent leur API historique.
"""
from typing import Dict

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QScrollArea, QVBoxLayout, QWidget)

from models import DownloadStatus
from theme import HEIGHT, LAYOUT, SPACE, T, icon, shadow
from ui.components import icon_button
from utils import format_speed, is_valid_url


class FloatDownloadRow(QFrame):
    pause_clicked = Signal(str)
    cancel_clicked = Signal(str)

    def __init__(self, dl, parent=None):
        super().__init__(parent)
        self.dl_id = dl.id
        self.setObjectName("float_row")
        self.setFixedHeight(HEIGHT["row"] + SPACE["md"])

        root = QHBoxLayout(self)
        root.setContentsMargins(SPACE["sm"] + 2, LAYOUT["label_gap"], SPACE["sm"],
                                LAYOUT["label_gap"])
        root.setSpacing(SPACE['sm'])

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(SPACE['xs'])
        self._name_lbl = QLabel(self._display_name(dl))
        self._name_lbl.setObjectName("label_body")
        self._name_lbl.setMaximumWidth(LAYOUT["float_w"] - SPACE["3xl"] * 2)
        left.addWidget(self._name_lbl)

        self._bar = QProgressBar()
        self._bar.setObjectName("progress_thin")
        self._bar.setRange(0, 100)
        self._bar.setValue(int(dl.progress))
        self._bar.setFixedHeight(5)
        self._bar.setTextVisible(False)
        left.addWidget(self._bar)

        self._info_lbl = QLabel(self._info_text(dl))
        self._info_lbl.setObjectName("label_meta")
        left.addWidget(self._info_lbl)
        root.addLayout(left, 1)

        self._p_btn = icon_button(
            "play" if dl.status == DownloadStatus.PAUSED else "pause",
            lambda: self.pause_clicked.emit(self.dl_id),
            tip="Reprendre" if dl.status == DownloadStatus.PAUSED else "Mettre en pause",
            size=HEIGHT["compact"])
        c_btn = icon_button("x", lambda: self.cancel_clicked.emit(self.dl_id),
                            tip="Retirer de la liste", size=HEIGHT["compact"], color=T("error"))
        root.addWidget(self._p_btn)
        root.addWidget(c_btn)

    @staticmethod
    def _display_name(dl) -> str:
        name = dl.video_title or dl.filename or dl.url.split("/")[-1] or dl.url
        return name[:36] + ("…" if len(name) > 36 else "")

    @staticmethod
    def _info_text(dl) -> str:
        if dl.status == DownloadStatus.EXTRACTING:
            return "Analyse des métadonnées…"
        if dl.status == DownloadStatus.MERGING:
            return "Fusion / conversion…"
        if dl.status == DownloadStatus.PAUSED:
            return f"En pause — {dl.progress:.0f} %"
        if dl.status == DownloadStatus.QUEUED:
            return "En attente d'un créneau"
        return f"{dl.progress:.0f} % · {format_speed(dl.speed)}"

    def update_dl(self, dl):
        indet = dl.status in (DownloadStatus.EXTRACTING, DownloadStatus.MERGING)
        self._bar.setRange(0, 0) if indet else self._bar.setRange(0, 100)
        if not indet:
            self._bar.setValue(int(dl.progress))
        self._name_lbl.setText(self._display_name(dl))
        self._info_lbl.setText(self._info_text(dl))
        paused = dl.status == DownloadStatus.PAUSED
        self._p_btn.setIcon(icon("play" if paused else "pause", T("text2"),
                                 HEIGHT["icon_sm"]))
        self._p_btn.setToolTip("Reprendre" if paused else "Mettre en pause")
        self._p_btn.setEnabled(not indet)


class FloatWindow(QWidget):
    def __init__(self, manager, config, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.manager = manager
        self.config = config
        self._drag_pos = QPoint()
        self._collapsed = False
        self._rows: Dict[str, FloatDownloadRow] = {}
        self._build()
        self._reposition()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(800)

    # ── Construction ────────────────────────────────────────────
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACE["sm"], SPACE["sm"], SPACE["sm"], SPACE["sm"])
        outer.setSpacing(0)

        self._card = QFrame()
        self._card.setObjectName("float_win")
        self._card.setMinimumWidth(LAYOUT["float_w"])
        shadow(self._card)
        outer.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("float_head")
        header.setFixedHeight(HEIGHT["control"] - SPACE["xs"] // 2)
        h_row = QHBoxLayout(header)
        h_row.setContentsMargins(SPACE["md"], 0, SPACE["sm"], 0)
        h_row.setSpacing(SPACE['sm'])
        glyph = QLabel()
        glyph.setPixmap(icon("download", T("accent"), HEIGHT["icon_sm"]).pixmap(
            HEIGHT["icon_sm"], HEIGHT["icon_sm"]))
        h_row.addWidget(glyph)
        title_lbl = QLabel("PyDM · Téléchargements")
        title_lbl.setObjectName("label_body")
        h_row.addWidget(title_lbl)
        h_row.addStretch()
        self._collapse_btn = icon_button("chevron-down", self._toggle_collapse,
                                         tip="Replier", size=24)
        self._collapse_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        h_row.addWidget(self._collapse_btn)
        close_btn = icon_button("x", self.hide, tip="Masquer la mini-fenêtre", size=24)
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        h_row.addWidget(close_btn)
        card_layout.addWidget(header)

        self._body = QWidget()
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setMaximumHeight(220)
        self._list_widget = QWidget()
        self._list_widget.setObjectName("float_list")
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(6, 6, 6, 6)
        self._list_layout.setSpacing(SPACE['xs'] // 2)
        self._list_layout.addStretch()
        self._scroll.setWidget(self._list_widget)
        body_layout.addWidget(self._scroll)

        self._empty_lbl = QLabel("Aucun téléchargement actif")
        self._empty_lbl.setObjectName("label_meta")
        self._empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_lbl.setContentsMargins(0, 14, 0, 14)
        body_layout.addWidget(self._empty_lbl)

        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFixedHeight(1)
        body_layout.addWidget(sep)

        url_row = QHBoxLayout()
        url_row.setContentsMargins(10, 8, 10, 10)
        url_row.setSpacing(LAYOUT['label_gap'])
        self._url_edit = QLineEdit()
        self._url_edit.setObjectName("float_url")
        self._url_edit.setPlaceholderText("Coller une URL…")
        self._url_edit.setFixedHeight(32)
        self._url_edit.returnPressed.connect(self._quick_add)
        add_btn = icon_button("plus", self._quick_add, tip="Ajouter cette URL", size=32,
                              color=T("accent_text"))
        add_btn.setObjectName("btn_primary")
        add_btn.setFixedSize(32, 32)
        url_row.addWidget(self._url_edit, 1)
        url_row.addWidget(add_btn)
        body_layout.addLayout(url_row)
        card_layout.addWidget(self._body)

    # ── Position / repli ────────────────────────────────────────
    def _reposition(self):
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.adjustSize()
        pos = self.config.get("float_pos")
        if isinstance(pos, (list, tuple)) and len(pos) == 2 \
                and geo.contains(int(pos[0]), int(pos[1])):
            self.move(int(pos[0]), int(pos[1]))
            return
        self.move(geo.right() - self.sizeHint().width() - 20, geo.top() + 80)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = QPoint()
            self.config.set("float_pos", [self.x(), self.y()])

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        self._body.setVisible(not self._collapsed)
        self._collapse_btn.setIcon(icon("chevron-left" if self._collapsed else "chevron-down",
                                        T("text2"), 16))
        self._collapse_btn.setToolTip("Déplier" if self._collapsed else "Replier")
        self.adjustSize()

    # ── Ajout rapide ────────────────────────────────────────────
    def _set_field_state(self, state: str) -> None:
        self._url_edit.setProperty("invalid", state == "error")
        self._url_edit.setProperty("valid", state == "ok")
        self._url_edit.style().unpolish(self._url_edit)
        self._url_edit.style().polish(self._url_edit)

    def _quick_add(self):
        url = self._url_edit.text().strip()
        if not url:
            return
        if not is_valid_url(url):
            self._set_field_state("error")
            self._url_edit.setToolTip("URL invalide : collez une adresse complète "
                                      "(http://, https://, ftp://…).")
        else:
            try:
                self.manager.add_download_ex(url)
            except ValueError:
                self._set_field_state("error")
            else:
                self._url_edit.clear()
                self._set_field_state("ok")
        QTimer.singleShot(1200, lambda: self._set_field_state(""))

    # ── Rafraîchissement ────────────────────────────────────────
    def _refresh(self):
        if self._collapsed:
            return
        with self.manager._lock:
            snapshot = list(self.manager.downloads)
        active = [d for d in snapshot
                  if d.is_active or d.status in (DownloadStatus.PAUSED, DownloadStatus.QUEUED)]
        active_ids = {d.id for d in active}
        for dl_id in [k for k in self._rows if k not in active_ids]:
            row = self._rows.pop(dl_id)
            self._list_layout.removeWidget(row)
            row.deleteLater()
        for dl in active[:8]:
            if dl.id in self._rows:
                self._rows[dl.id].update_dl(dl)
            else:
                row = FloatDownloadRow(dl)
                row.pause_clicked.connect(self._on_pause)
                row.cancel_clicked.connect(self._on_cancel)
                self._list_layout.insertWidget(self._list_layout.count() - 1, row)
                self._rows[dl.id] = row
        has_active = bool(active)
        self._empty_lbl.setVisible(not has_active)
        self._scroll.setVisible(has_active)
        self.adjustSize()

    def _on_pause(self, dl_id: str):
        dl = self.manager.get_download(dl_id)
        if dl:
            if dl.status == DownloadStatus.PAUSED:
                self.manager.resume_download(dl_id)
            else:
                self.manager.pause_download(dl_id)

    def _on_cancel(self, dl_id: str):
        dl = self.manager.get_download(dl_id)
        if not dl:
            return
        r = QMessageBox.question(
            self, "Retirer",
            f"Retirer « {dl.filename or dl.url[:40]} » ?\n"
            "Les données partielles seront supprimées.")
        if r == QMessageBox.StandardButton.Yes:
            self.manager.cancel_download(dl_id)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and not self._drag_pos.isNull():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
