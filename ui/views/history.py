"""Écran Historique — base SQLite comme source de vérité.

Recherche et filtres exécutés en SQL (indexés, insensibles à la casse),
pagination par paliers, tri numérique par colonne, actions par ligne et export
CSV complet.
"""

import os
from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMenu,
    QMessageBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ui.components import (ActionRow, EmptyState, PageHeader, SearchField, SelectField,
                           button)
from utils import format_size
from theme import HEIGHT, LAYOUT, SPACE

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
        self.setObjectName("page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(LAYOUT["page"], SPACE["lg"] + SPACE["xs"], LAYOUT["page"], SPACE["lg"])
        layout.setSpacing(SPACE['md'])

        self.header = PageHeader("Historique", "Tout ce qui a été téléchargé, "
                                 "interrogeable et exportable.", icon_name="clock")
        self.count_lbl = QLabel()
        self.count_lbl.setObjectName("label_meta")
        self.header.add_action(self.count_lbl)
        self.header.add_action(button("Actualiser", "ghost", self.refresh,
                                      icon_name="refresh"))
        self.header.add_action(button("Exporter", "secondary", self._export,
                                      tip="Exporter tout l'historique en CSV",
                                      icon_name="list"))
        self.header.add_action(button("Effacer tout", "danger", self._clear,
                                      tip="Supprimer définitivement l'historique",
                                      icon_name="trash"))
        layout.addWidget(self.header)

        flt = QHBoxLayout()
        flt.setSpacing(SPACE['sm'])
        self.search_input = SearchField("Rechercher un nom de fichier ou une URL…", width=280)
        self.search_input.textChanged.connect(self._fill)
        flt.addWidget(self.search_input, 1)
        self.type_combo = SelectField(width=150)
        self.type_combo.addItems(["Tous les types", "HTTP", "FTP", "SFTP", "VIDEO"])
        self.type_combo.currentIndexChanged.connect(self._fill)
        flt.addWidget(self.type_combo)
        self.cat_combo = SelectField(width=180)
        self.cat_combo.addItems(["Toutes catégories", "Video", "Music", "Documents",
                                 "Programs", "Compressed", "Images", "Other"])
        self.cat_combo.currentIndexChanged.connect(self._fill)
        flt.addWidget(self.cat_combo)
        self.b_more = button("Afficher plus", "ghost", self._more,
                             tip="Charger les lignes suivantes (recherche paginée)",
                             icon_name="chevron-down")
        self.b_more.setVisible(False)
        flt.addWidget(self.b_more)
        layout.addLayout(flt)

        self.table = QTableWidget(0, len(_COLS))
        self.table.setHorizontalHeaderLabels(_COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setAlternatingRowColors(False)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(HEIGHT["row"])
        self.table.setSortingEnabled(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.itemSelectionChanged.connect(self._sel_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._open_file())
        layout.addWidget(self.table, 1)

        self.empty_state = EmptyState(
            "clock", "Historique vide",
            "Les téléchargements terminés apparaîtront ici, avec leur taille, "
            "leur date et un lien vers le fichier.")
        self.empty_state.setVisible(False)
        layout.addWidget(self.empty_state, 1)

        self.b_file = button("Ouvrir le fichier", "secondary", self._open_file,
                             icon_name="external")
        self.b_dir = button("Ouvrir le dossier", "secondary", self._open_dir,
                            icon_name="folder")
        self.b_again = button("Re-télécharger", "secondary", self._again,
                              icon_name="refresh")
        self.b_copy = button("Copier l'URL", "secondary", self._copy_url,
                             icon_name="copy")
        self.b_del = button("Supprimer la ligne", "danger", self._delete_row,
                            icon_name="trash")
        self._sel_btns = [self.b_file, self.b_dir, self.b_again, self.b_copy, self.b_del]
        self.actions = ActionRow(self._sel_btns)
        layout.addWidget(self.actions)
        self._sel_changed()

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
        if hasattr(self, "empty_state"):
            vide = not self._rows
            self.empty_state.setVisible(vide)
            self.table.setVisible(not vide)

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
