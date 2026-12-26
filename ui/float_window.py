"""
PyDM Ultimate v4.2 — Floating Mini-Window
"""

from typing import Dict

from PySide6.QtWidgets import (
    QMessageBox, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QLineEdit, QProgressBar,
)
from PySide6.QtCore import Qt, QTimer, QPoint, Signal

from models  import DownloadStatus
from themes  import T
from utils   import format_speed, is_valid_url


class FloatDownloadRow(QFrame):
    pause_clicked  = Signal(str)
    cancel_clicked = Signal(str)

    def __init__(self, dl, parent=None):
        super().__init__(parent)
        self.dl_id = dl.id
        self.setFixedHeight(56)

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 4, 10, 4)
        root.setSpacing(8)

        left = QVBoxLayout()
        left.setSpacing(2)
        name = self._display_name(dl)
        self._name_lbl = QLabel(name)
        self._name_lbl.setStyleSheet(
            f"color:{T('text1')};font-size:11px;font-weight:600;")
        self._name_lbl.setMaximumWidth(200)
        left.addWidget(self._name_lbl)

        self._bar = QProgressBar()
        self._bar.setRange(0, 100)
        self._bar.setValue(int(dl.progress))
        self._bar.setFixedHeight(5)
        self._bar.setTextVisible(False)
        self._bar.setStyleSheet(
            f"QProgressBar{{background:{T('bg3')};border-radius:2px;}}"
            f"QProgressBar::chunk{{background:{T('accent')};border-radius:2px;}}"
        )
        left.addWidget(self._bar)

        self._info_lbl = QLabel(self._info_text(dl))
        self._info_lbl.setStyleSheet(f"color:{T('text2')};font-size:10px;")
        left.addWidget(self._info_lbl)
        root.addLayout(left, 1)

        btn_css = (
            f"QPushButton{{background:{T('bg3')};border:none;border-radius:4px;"
            f"color:{T('text2')};font-size:12px;padding:2px;}}"
            f"QPushButton:hover{{background:{T('accent')};color:white;}}"
        )
        p_btn = QPushButton("▶" if dl.status == DownloadStatus.PAUSED else "⏸")
        p_btn.setFixedSize(24, 24)
        p_btn.setStyleSheet(btn_css)
        p_btn.clicked.connect(lambda: self.pause_clicked.emit(self.dl_id))

        c_btn = QPushButton("✕")
        c_btn.setFixedSize(24, 24)
        c_btn.setStyleSheet(btn_css)
        c_btn.clicked.connect(lambda: self.cancel_clicked.emit(self.dl_id))

        root.addWidget(p_btn)
        root.addWidget(c_btn)
        self._p_btn = p_btn

    @staticmethod
    def _display_name(dl) -> str:
        n = dl.video_title or dl.filename or dl.url.split("/")[-1] or dl.url
        return n[:36]

    @staticmethod
    def _info_text(dl) -> str:
        if dl.status == DownloadStatus.EXTRACTING:
            return "Analyse…"
        if dl.status == DownloadStatus.MERGING:
            return "Fusion / conversion…"
        if dl.status == DownloadStatus.PAUSED:
            return f"En pause — {dl.progress:.0f}%"
        if dl.status == DownloadStatus.QUEUED:
            return "En attente"
        return f"{dl.progress:.0f}%  {format_speed(dl.speed)}"

    def update_dl(self, dl):
        indet = dl.status in (DownloadStatus.EXTRACTING, DownloadStatus.MERGING)
        self._bar.setRange(0, 0) if indet else self._bar.setRange(0, 100)
        if not indet:
            self._bar.setValue(int(dl.progress))
        self._name_lbl.setText(self._display_name(dl))
        self._info_lbl.setText(self._info_text(dl))
        self._p_btn.setText("▶" if dl.status == DownloadStatus.PAUSED else "⏸")
        self._p_btn.setEnabled(not indet)


class FloatWindow(QWidget):
    def __init__(self, manager, config, parent=None):
        super().__init__(
            parent,  # FIX: honor parent (was hard-coded None)
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.manager    = manager
        self.config     = config
        self._drag_pos  = QPoint()
        self._collapsed = False
        self._rows: Dict[str, FloatDownloadRow] = {}
        self._build()
        self._reposition()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(800)

    def _input_style(self, border_color: str = None) -> str:
        # FIX: build the style directly; no str.replace on colors.
        color = border_color or T("border")
        return (
            f"QLineEdit{{background:{T('bg1')};border:1px solid {color};"
            f"border-radius:6px;color:{T('text1')};padding:0 8px;font-size:11px;}}"
            f"QLineEdit:focus{{border-color:{T('accent')};}}"
        )

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(0)

        self._card = QFrame()
        self._card.setObjectName("float_card")
        self._card.setStyleSheet(
            f"QFrame#float_card{{background:{T('bg2')};"
            f"border:1px solid {T('border')};border-radius:10px;}}")
        self._card.setMinimumWidth(300)
        outer.addWidget(self._card)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("float_header")
        header.setFixedHeight(36)
        header.setStyleSheet(
            f"QFrame#float_header{{background:{T('bg3')};border-radius:10px 10px 0 0;"
            f"border-bottom:1px solid {T('border')};}}")
        h_row = QHBoxLayout(header)
        h_row.setContentsMargins(10, 0, 8, 0)
        h_row.setSpacing(6)
        icon_lbl = QLabel("⬇")
        icon_lbl.setStyleSheet(f"color:{T('accent')};font-size:14px;font-weight:bold;")
        title_lbl = QLabel("PyDM  —  Téléchargements")
        title_lbl.setStyleSheet(f"color:{T('text1')};font-size:11px;font-weight:600;")
        h_row.addWidget(icon_lbl)
        h_row.addWidget(title_lbl)
        h_row.addStretch()

        btn_css = (
            f"QPushButton{{background:transparent;border:none;color:{T('text2')};"
            f"font-size:13px;padding:0 2px;}}"
            f"QPushButton:hover{{color:{T('accent')};}}")
        self._collapse_btn = QPushButton("▲")
        self._collapse_btn.setFixedSize(22, 22)
        self._collapse_btn.setStyleSheet(btn_css)
        self._collapse_btn.clicked.connect(self._toggle_collapse)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(22, 22)
        close_btn.setStyleSheet(btn_css)
        close_btn.clicked.connect(self.hide)

        h_row.addWidget(self._collapse_btn)
        h_row.addWidget(close_btn)
        card_layout.addWidget(header)

        self._body = QWidget()
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(
            "QScrollArea{border:none;background:transparent;}"
            f"QScrollBar:vertical{{background:{T('bg2')};width:6px;border-radius:3px;}}"
            f"QScrollBar::handle:vertical{{background:{T('accent')};border-radius:3px;}}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}")
        self._scroll.setMaximumHeight(220)

        self._list_widget = QWidget()
        self._list_widget.setStyleSheet("background:transparent;")
        self._list_layout = QVBoxLayout(self._list_widget)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(1)
        self._list_layout.addStretch()
        self._scroll.setWidget(self._list_widget)
        body_layout.addWidget(self._scroll)

        self._empty_lbl = QLabel("Aucun téléchargement actif")
        self._empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_lbl.setStyleSheet(
            f"color:{T('text3')};font-size:11px;padding:12px;")
        body_layout.addWidget(self._empty_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color:{T('border')};margin:0 8px;")
        body_layout.addWidget(sep)

        url_row = QHBoxLayout()
        url_row.setContentsMargins(10, 8, 10, 10)
        url_row.setSpacing(6)
        self._url_edit = QLineEdit()
        self._url_edit.setPlaceholderText("Coller une URL…")
        self._url_edit.setFixedHeight(30)
        self._url_edit.setStyleSheet(self._input_style())
        self._url_edit.returnPressed.connect(self._quick_add)

        add_btn = QPushButton("➕")
        add_btn.setFixedSize(30, 30)
        add_btn.setStyleSheet(
            f"QPushButton{{background:{T('accent')};border:none;border-radius:6px;"
            f"color:white;font-size:13px;}}"
            f"QPushButton:hover{{background:{T('accent2')};}}")
        add_btn.clicked.connect(self._quick_add)
        url_row.addWidget(self._url_edit, 1)
        url_row.addWidget(add_btn)
        body_layout.addLayout(url_row)
        card_layout.addWidget(self._body)

    def _reposition(self):
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        pos = self.config.get("float_pos")
        if isinstance(pos, (list, tuple)) and len(pos) == 2 and screen.contains(int(pos[0]), int(pos[1])):
            self.move(int(pos[0]), int(pos[1]))
            return
        self.move(screen.right() - self.sizeHint().width() - 20, screen.top() + 80)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = QPoint()
            self.config.set("float_pos", [self.x(), self.y()])

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        self._body.setVisible(not self._collapsed)
        self._collapse_btn.setText("▼" if self._collapsed else "▲")
        self.adjustSize()

    def _quick_add(self):
        url = self._url_edit.text().strip()
        if not url:
            return
        if is_valid_url(url):
            try:
                self.manager.add_download_ex(url)
            except ValueError:
                self._url_edit.setStyleSheet(self._input_style(T("error")))
                return
            self._url_edit.clear()
            self._url_edit.setStyleSheet(self._input_style(T("success")))
        else:
            self._url_edit.setStyleSheet(self._input_style(T("error")))
        QTimer.singleShot(1200, lambda: self._url_edit.setStyleSheet(self._input_style()))

    def _refresh(self):
        if self._collapsed:
            return
        with self.manager._lock:
            snapshot = list(self.manager.downloads)
        active = [d for d in snapshot
                  if d.is_active or d.status in (DownloadStatus.PAUSED, DownloadStatus.QUEUED)]
        active_ids = {d.id for d in active}
        stale = [k for k in self._rows if k not in active_ids]
        for dl_id in stale:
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
        r = QMessageBox.question(self, "Retirer", f"Retirer « {dl.filename or dl.url[:40]} » ?\nLes données partielles seront supprimées.")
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