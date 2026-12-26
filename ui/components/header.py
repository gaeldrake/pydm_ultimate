"""En-tête de page : titre, sous-titre (compteurs) et actions à droite.

Sous 820 px de large, les actions passent sur une seconde ligne : à la taille
minimale (960 × 640) aucun titre ni bouton n'est coupé. Le repli se fait dans un
``QGridLayout`` (aucune position absolue) et le sous-titre est élidé proprement.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QSizePolicy,
                               QVBoxLayout, QWidget)

from theme import HEIGHT, LAYOUT, SPACE, T, icon

WRAP_WIDTH = LAYOUT["header_wrap"]       # seuil de repli des actions


class ElidedLabel(QLabel):
    """QLabel qui abrège son texte (« … ») au lieu de déborder de sa colonne."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:          # noqa: N802 (API Qt)
        self._full = text
        super().setText(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        fm = QFontMetrics(self.font())
        width = max(0, self.width())
        super().setText(fm.elidedText(self._full, Qt.TextElideMode.ElideRight, width))


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", icon_name: str = None, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(HEIGHT["header"])
        # `Maximum` : l'en-tête garde sa hauteur naturelle même quand la page
        # n'a pas de zone extensible (table vide, liste masquée…).
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.setMinimumWidth(0)
        self._bare = False
        self._pending_width = 0
        self._scheduled = False
        self._scheduler = QTimer(self)
        self._scheduler.setSingleShot(True)
        self._scheduler.setInterval(0)
        self._scheduler.timeout.connect(self._deferred_reflow)

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(SPACE["md"])
        self._grid.setVerticalSpacing(SPACE["sm"])
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 0)

        # ── Bloc titre : icône (optionnelle) + titre + sous-titre ────
        title_box = QWidget()
        trow = QHBoxLayout(title_box)
        trow.setContentsMargins(0, 0, 0, 0)
        trow.setSpacing(SPACE["md"])
        self._glyph = None
        if icon_name:
            glyph = QLabel()
            self._glyph = glyph
            glyph.setPixmap(icon(icon_name, T("accent2"), HEIGHT["icon_lg"]).pixmap(
                HEIGHT["icon_lg"], HEIGHT["icon_lg"]))
            glyph.setFixedSize(HEIGHT["icon_lg"], HEIGHT["icon_lg"])
            glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box = QVBoxLayout()
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)
            box.addStretch(1)
            trow.addLayout(box)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(SPACE["xs"] // 2)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("page_title")
        self.subtitle_lbl = ElidedLabel(subtitle)
        self.subtitle_lbl.setObjectName("page_subtitle")
        self.subtitle_lbl.setVisible(bool(subtitle))
        texts.addWidget(self.title_lbl)
        texts.addWidget(self.subtitle_lbl)
        trow.addLayout(texts, 1)
        self._grid.addWidget(title_box, 0, 0, 1, 2)

        # ── Actions : même ligne à droite, ou seconde ligne si étroit ──
        self._actions_box = QWidget()
        self._actions = QHBoxLayout(self._actions_box)
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSpacing(SPACE["sm"])
        self._grid.addWidget(self._actions_box, 0, 1,
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    # ── API ─────────────────────────────────────────────────────────
    def add_action(self, widget):
        self._actions.addWidget(widget)
        return widget

    def add_stretch(self):
        self._actions.addStretch(1)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_lbl.setText(text)
        self.subtitle_lbl.setVisible(bool(text))

    def set_icon(self, icon_name: str) -> None:
        if self._glyph is not None:
            self._glyph.setPixmap(icon(icon_name, T("accent2"),
                                       HEIGHT["icon_lg"]).pixmap(
                HEIGHT["icon_lg"], HEIGHT["icon_lg"]))

    # ── Repli responsive ────────────────────────────────────────────
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._pending_width = event.size().width()
        self._scheduler.start()

    def _deferred_reflow(self) -> None:
        self._scheduled = False
        self._reflow(self._pending_width)

    def _reflow(self, width: int) -> None:
        """Actions à droite sur la même ligne, ou sous le titre si étroit."""
        wrapped = width < WRAP_WIDTH
        if wrapped == self._bare:
            return
        self._bare = wrapped
        if wrapped:
            self._grid.addWidget(self._actions_box, 1, 0, 1, 2,
                                 Qt.AlignmentFlag.AlignLeft)
        else:
            self._grid.addWidget(self._actions_box, 0, 1, 1, 1,
                                 Qt.AlignmentFlag.AlignRight
                                 | Qt.AlignmentFlag.AlignVCenter)
        self._settle()

    def _settle(self) -> None:
        """Recalcule la hauteur de l'en-tête et la répercute dans les ancêtres."""
        self._grid.invalidate()
        self.setMinimumHeight(max(HEIGHT["header"], self._grid.sizeHint().height()))
        self.updateGeometry()
        chain, parent = [], self.parentWidget()
        while parent is not None:
            lay = parent.layout()
            if lay is not None:
                lay.invalidate()
                chain.append(lay)
            parent = parent.parentWidget()
        for lay in reversed(chain):
            lay.activate()
