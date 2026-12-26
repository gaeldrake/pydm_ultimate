"""
PyDM Ultimate v4.2 — Page Historique
Tri par colonne (taille numérique), filtres, actions par ligne, rafraîchissement automatique.
"""

import os
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMenu, QMessageBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from themes import T
from ui.widgets import make_btn
from utils import format_size

_ROLE = Qt.ItemDataRole.UserRole
_COLS = ["Fichier", "Plateforme", "Taille", "Date", "Catégorie", "Type", "URL"]
_PAGE = 500          # lignes chargées par palier (recherche SQL paginée)


class _Item(QTableWidgetItem):
    """Item triable sur une clé numérique (taille, date) plutôt que sur le texte."""
    def __init__(self, text: str, key=None):
        super().__init__(text)
        self._key = text.lower() if key is None else key

    def __lt__(self, other):
        k = getattr(other, "_key", other.text().lower())
        try:
            return self._key < k
        except TypeError:
            return str(self._key) < str(k)


class HistoryPage(QWidget):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self._rows = []
        self._limit = _PAGE
        self._total = 0
        self._build_ui()
        manager.ui_event.connect(self._on_event)
        self.refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        title = QLabel("📋 Historique")
        title.setObjectName("page_title")
        layout.addWidget(title)

        ctrl = QHBoxLayout()
        ctrl.addWidget(make_btn("🔄 Actualiser", "btn_secondary", self.refresh))
        ctrl.addWidget(make_btn("📊 Exporter CSV", "btn_secondary", self._export))
        ctrl.addWidget(make_btn("🗑 Effacer tout", "btn_danger", self._clear))
        self.b_more = make_btn("⤓ Afficher plus", "btn_secondary", self._more,
                               tip="Charger les lignes suivantes (recherche paginée)")
        self.b_more.setVisible(False)
        ctrl.addWidget(self.b_more)
        ctrl.addStretch()
        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet(f"color:{T('text2')}; font-size:11px;")
        ctrl.addWidget(self.count_lbl)
        layout.addLayout(ctrl)

        flt = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Rechercher (nom, URL)…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._fill)
        flt.addWidget(self.search_input, 1)
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Tous les types", "HTTP", "FTP", "SFTP", "VIDEO"])
        self.type_combo.currentIndexChanged.connect(self._fill)
        flt.addWidget(self.type_combo)
        self.cat_combo = QComboBox()
        self.cat_combo.addItems(["Toutes catégories", "Video", "Music", "Documents",
                                 "Programs", "Compressed", "Images", "Other"])
        self.cat_combo.currentIndexChanged.connect(self._fill)
        flt.addWidget(self.cat_combo)
        layout.addLayout(flt)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.itemSelectionChanged.connect(self._sel_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._open_file())
        layout.addWidget(self.table, 1)

        act = QHBoxLayout()
        self.b_file = make_btn("📄 Ouvrir le fichier", "btn_secondary", self._open_file)
        self.b_dir = make_btn("📂 Ouvrir le dossier", "btn_secondary", self._open_dir)
        self.b_again = make_btn("🔁 Re-télécharger", "btn_secondary", self._again)
        self.b_copy = make_btn("📋 Copier l'URL", "btn_secondary", self._copy_url)
        self.b_del = make_btn("🗑 Supprimer la ligne", "btn_danger", self._delete_row)
        self._sel_btns = [self.b_file, self.b_dir, self.b_again, self.b_copy, self.b_del]
        for b in self._sel_btns:
            act.addWidget(b)
        act.addStretch()
        layout.addLayout(act)
        self._sel_changed()

    # ── Données ──────────────────────────────────────────────────

    def _on_event(self, event, data):
        if event in ("completed", "refresh"):
            self.refresh()

    def refresh(self, *_):
        """Recharge depuis SQLite (source de vérité, pas le cache mémoire)."""
        self._load(reset=True)

    def _entry(self, row: int):
        it = self.table.item(row, 0)
        return it.data(_ROLE) if it else None

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        return self._entry(rows[0].row()) if rows else None

    # ── Requête ──────────────────────────────────────────────────

    def _filters(self) -> dict:
        """Filtres envoyés à SQLite (indexés) — plus de scan Python."""
        return {
            "query": self.search_input.text().strip(),
            "type_filter": ("" if self.type_combo.currentIndex() == 0
                            else self.type_combo.currentText()),
            "category": ("" if self.cat_combo.currentIndex() == 0
                         else self.cat_combo.currentText()),
        }

    def _load(self, reset: bool = False):
        if reset:
            self._limit = _PAGE
        filters = self._filters()
        self._total = self.manager.history_count(**filters)
        self._rows = self.manager.search_history(limit=self._limit, **filters)
        self._render()
        self.b_more.setVisible(self._total > len(self._rows))

    def _more(self):
        self._limit += _PAGE
        self._load()

    def _fill(self, *_):
        self._load(reset=True)

    def _render(self):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._rows))
        for r, h in enumerate(self._rows):
            size = int(h.get("size") or 0)
            date_raw = h.get("date") or ""
            try:
                date_txt = datetime.fromisoformat(date_raw).strftime("%d/%m/%Y %H:%M")
            except Exception:
                date_txt = date_raw
            missing = bool(h.get("path")) and not os.path.exists(h["path"])
            name = _Item(("⚠ " if missing else "") + (h.get("filename") or ""))
            name.setData(_ROLE, h)
            name.setToolTip("Fichier absent du disque (déplacé ou supprimé)" if missing
                            else (h.get("path") or ""))
            cells = [name, _Item(h.get("platform") or "—"), _Item(format_size(size), size),
                     _Item(date_txt, date_raw), _Item(h.get("category") or "—"),
                     _Item(h.get("type") or "—"), _Item(h.get("url") or "")]
            for c, cell in enumerate(cells):
                self.table.setItem(r, c, cell)
        self.table.setSortingEnabled(True)
        total_bytes = sum(int(h.get("size") or 0) for h in self._rows)
        shown = f"{len(self._rows)} / {self._total}" if self._total > len(self._rows) \
            else f"{len(self._rows)}"
        self.count_lbl.setText(f"{shown} entrée(s) · {format_size(total_bytes)}")
        self._sel_changed()

    # ── Actions ──────────────────────────────────────────────────

    def _sel_changed(self):
        e = self._selected()
        has = e is not None
        for b in self._sel_btns:
            b.setEnabled(has)
        if has:
            exists = bool(e.get("path")) and os.path.exists(e["path"])
            self.b_file.setEnabled(exists and os.path.isfile(e["path"]))
            self.b_dir.setEnabled(exists or bool(e.get("path") and os.path.isdir(os.path.dirname(e["path"]))))

    def _open_file(self):
        e = self._selected()
        if e and e.get("path") and os.path.isfile(e["path"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(e["path"]))

    def _open_dir(self):
        e = self._selected()
        if not e or not e.get("path"):
            return
        p = e["path"]
        d = p if os.path.isdir(p) else os.path.dirname(p)
        if os.path.isdir(d):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _again(self):
        e = self._selected()
        if e:
            try:
                self.manager.add_download_ex(e["url"])
                self.count_lbl.setText("✅ Ajouté à la file de téléchargement")
            except ValueError:
                QMessageBox.warning(self, "URL invalide", e.get("url", ""))

    def _copy_url(self):
        e = self._selected()
        if e:
            QGuiApplication.clipboard().setText(e.get("url", ""))

    def _delete_row(self):
        e = self._selected()
        if e:
            self.manager.delete_history_entry(e)

    def _menu(self, pos):
        if not self._selected():
            return
        m = QMenu(self)
        for label, fn, enabled in (("Ouvrir le fichier", self._open_file, self.b_file.isEnabled()),
                                    ("Ouvrir le dossier", self._open_dir, self.b_dir.isEnabled()),
                                    ("Re-télécharger", self._again, True),
                                    ("Copier l'URL", self._copy_url, True),
                                    ("Supprimer la ligne", self._delete_row, True)):
            m.addAction(label, fn).setEnabled(enabled)
        m.exec(self.table.viewport().mapToGlobal(pos))

    def _export(self):
        fp, _ = QFileDialog.getSaveFileName(self, "Exporter l'historique", "historique.csv", "CSV (*.csv)")
        if fp:
            if not fp.lower().endswith(".csv"):
                fp += ".csv"
            ok = self.manager.export_history_csv(fp)
            self.count_lbl.setText("✅ Exporté" if ok else "❌ Export impossible")

    def _clear(self):
        r = QMessageBox.question(self, "Effacer l'historique", "Effacer tout l'historique ?")
        if r == QMessageBox.StandardButton.Yes:
            self.manager.clear_history()
