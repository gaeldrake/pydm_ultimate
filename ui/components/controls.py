"""Contrôles composés : interrupteur, chiffre clé, grille de cartes responsive.

* ``Switch`` — case à cocher qui *ressemble* à un interrupteur. C'est un
  ``QCheckBox`` : `isChecked()`, `setChecked()`, `toggled` restent disponibles.
* ``KpiTile`` — chiffre clé (28 px / 700) + libellé (12 px / 500).
* ``CardGrid`` — grille qui passe de 4 à 2 colonnes quand la fenêtre rétrécit,
  puis 1 colonne sous 720 px de contenu.

Aucune valeur en dur : tout vient de ``theme`` (tokens + QSS).
"""
from PySide6.QtCore import (Property, QEasingCurve, QPropertyAnimation, QRectF,
                            Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QLabel,
                               QSizePolicy, QVBoxLayout, QWidget)

from theme import DURATION, LAYOUT, SPACE, T

def _scheduler(owner, callback):
    """Minuterie zéro-délai possédée par ``owner``.

    Différer le remaniement évite de modifier une grille pendant la passe de
    layout ; la minuterie est fille du widget, donc elle disparaît avec lui
    (plus aucun rappel sur un objet C++ déjà détruit lors d'un changement de
    thème).
    """
    timer = QTimer(owner)
    timer.setSingleShot(True)
    timer.setInterval(0)
    timer.timeout.connect(callback)
    return timer


def _settle(widget) -> None:
    """Force le recalcul de géométrie après un remaniement de grille.

    Modifier un ``QGridLayout`` pendant un `resizeEvent` ne suffit pas : Qt
    garde l'ancienne taille de l'élément et de ses ancêtres. On invalide donc
    toute la chaîne de layouts jusqu'à la fenêtre, puis on la réactive du haut
    vers le bas.
    """
    grid = getattr(widget, "_grid", None)
    if grid is not None:
        grid.invalidate()
        # La hauteur minimale suit la hauteur réelle de la grille : c'est le
        # signal que Qt répercute de façon fiable dans les ancêtres.
        widget.setMinimumHeight(grid.sizeHint().height())
    widget.updateGeometry()

    chain, parent = [], widget.parentWidget()
    while parent is not None:
        lay = parent.layout()
        if lay is not None:
            lay.invalidate()
            chain.append(lay)
        parent = parent.parentWidget()
    for lay in reversed(chain):
        lay.activate()


# ═══════════════════════════════════════════════════════════════════════════
#  Interrupteur
# ═══════════════════════════════════════════════════════════════════════════

class Switch(QCheckBox):
    """Case à cocher dessinée comme un interrupteur (API QCheckBox conservée)."""

    TRACK_W = 40
    TRACK_H = 22
    KNOB = 16

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self._offset = 1.0 if self.isChecked() else 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(SPACE["2xl"])
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(DURATION["fast"])
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    # -- animation du curseur -------------------------------------------
    def get_knob(self) -> float:
        return self._offset

    def set_knob(self, value: float) -> None:
        self._offset = value
        self.update()

    knob = Property(float, get_knob, set_knob)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    # -- dessin ----------------------------------------------------------
    def sizeHint(self):
        hint = super().sizeHint()
        hint.setHeight(max(hint.height(), 32))
        hint.setWidth(hint.width() + self.TRACK_W + SPACE["md"])
        return hint

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        top = (self.height() - self.TRACK_H) / 2
        track = QRectF(0, top, self.TRACK_W, self.TRACK_H)

        on = self._offset
        base = QColor(T("accent") if self.isEnabled() else T("bg5"))
        off = QColor(T("bg5") if self.isEnabled() else T("bg1"))
        track_color = QColor(
            round(off.red() + (base.red() - off.red()) * on),
            round(off.green() + (base.green() - off.green()) * on),
            round(off.blue() + (base.blue() - off.blue()) * on),
        )
        if not self.isEnabled():
            track_color = QColor(T("bg1"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(track, self.TRACK_H / 2, self.TRACK_H / 2)

        knob_x = track.x() + 3 + (self.TRACK_W - self.KNOB - 6) * on
        painter.setBrush(QColor(T("text0") if self.isEnabled() else T("text3")))
        painter.drawEllipse(QRectF(knob_x, top + 3, self.KNOB, self.KNOB))

        if self.text():
            painter.setPen(QColor(T("text1") if self.isEnabled() else T("text3")))
            painter.setFont(self.font())
            text_rect = self.rect().adjusted(self.TRACK_W + SPACE["md"], 0, 0, 0)
            painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignLeft
                                            | Qt.AlignmentFlag.AlignVCenter),
                             self.text())
        painter.end()

    def hitButton(self, pos) -> bool:      # toute la ligne est cliquable
        return self.rect().contains(pos)


# ═══════════════════════════════════════════════════════════════════════════
#  Chiffre clé
# ═══════════════════════════════════════════════════════════════════════════

class KpiTile(QFrame):
    """Chiffre clé : valeur 28/700, libellé 12/500, précision optionnelle."""

    def __init__(self, label: str, value: str = "—", hint: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE["md"], SPACE["md"], SPACE["md"], SPACE["md"])
        lay.setSpacing(SPACE["xs"] // 2)

        self.value_lbl = QLabel(value)
        self.value_lbl.setObjectName("kpi_value")
        self.label_lbl = QLabel(label)
        self.label_lbl.setObjectName("kpi_label")
        self.hint_lbl = QLabel(hint)
        self.hint_lbl.setObjectName("kpi_hint")
        self.hint_lbl.setVisible(bool(hint))
        lay.addWidget(self.value_lbl)
        lay.addWidget(self.label_lbl)
        lay.addWidget(self.hint_lbl)

    def set_value(self, value: str, hint: str = None) -> None:
        self.value_lbl.setText(value)
        if hint is not None:
            self.hint_lbl.setText(hint)
            self.hint_lbl.setVisible(bool(hint))

    def set_accent(self, role: str = "text0") -> None:
        """Teinte la valeur (``success``, ``error``, ``warning``…)."""
        self.value_lbl.setStyleSheet("")        # jamais de style en ligne
        self.value_lbl.setProperty("role", role)
        self.value_lbl.style().unpolish(self.value_lbl)
        self.value_lbl.style().polish(self.value_lbl)


# ═══════════════════════════════════════════════════════════════════════════
#  Grille de cartes responsive
# ═══════════════════════════════════════════════════════════════════════════

class CardGrid(QWidget):
    """Grille de cartes : 4 colonnes, 2 sous le seuil, 1 en très étroit.

    Répartition via ``QGridLayout`` et facteurs de stretch : aucune position
    absolue, aucun calcul de géométrie manuel.
    """

    columns_changed = Signal(int)

    def __init__(self, widgets=(), columns: int = None, parent=None):
        super().__init__(parent)
        self._items = []
        self._columns = columns or LAYOUT["grid_cols"]
        self._active = 0
        self._pending_width = 0
        self._scheduled = False
        self._scheduler = _scheduler(self, self._deferred_relayout)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(LAYOUT["gap"])
        self._grid.setVerticalSpacing(LAYOUT["gap"])
        for w in widgets:
            self.add(w)
        self._relayout(force=True)      # les widgets ont un parent dès le départ

    def add(self, widget: QWidget) -> QWidget:
        self._items.append(widget)
        self._relayout(force=True)
        return widget

    # -- responsive ------------------------------------------------------
    def _columns_for_width(self, width: int) -> int:
        if width < LAYOUT["grid_breakpoint_1"]:
            return 1
        if width < LAYOUT["grid_breakpoint"]:
            return min(LAYOUT["grid_cols_narrow"], self._columns)
        return self._columns

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._pending_width = event.size().width()
        # Le remaniement est différé : modifier une grille pendant la passe de
        # layout laisserait les widgets à leur ancienne taille (chevauchements).
        self._scheduler.start()

    def _deferred_relayout(self) -> None:
        self._scheduled = False
        self._relayout(self._pending_width)

    def _relayout(self, width: int = None, force: bool = False) -> None:
        width = self.width() if width is None else width
        cols = max(1, self._columns_for_width(width))
        if not force and cols == self._active and \
                self._grid.count() == len(self._items):
            return
        self._active = cols
        for i in range(self._grid.count()):
            item = self._grid.takeAt(0)
            if item and item.widget():
                item.widget().setParent(self)
        for index, widget in enumerate(self._items):
            self._grid.addWidget(widget, index // cols, index % cols)
        for col in range(self._columns):
            self._grid.setColumnStretch(col, 1 if col < cols else 0)
        _settle(self)
        self.columns_changed.emit(cols)


def kpi_row(*tiles) -> CardGrid:
    """Raccourci : une rangée de chiffres clés en grille 4 → 2."""
    grid = CardGrid(tiles)
    grid.setObjectName("card_pad")
    return grid


# ═══════════════════════════════════════════════════════════════════════════
#  Rangée d'actions qui se replie
# ═══════════════════════════════════════════════════════════════════════════

class ActionRow(QWidget):
    """Rangée de boutons qui passe à la ligne quand la place manque.

    À 960 px de large (taille minimale de la fenêtre), une rangée de cinq
    boutons ne tient pas : au lieu de couper les libellés, la rangée se replie
    dans un ``QGridLayout``. Le nombre de colonnes est recalculé à chaque
    redimensionnement à partir de la largeur réelle de chaque bouton.
    """

    def __init__(self, widgets=(), parent=None):
        super().__init__(parent)
        self._items = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(SPACE["sm"])
        self._grid.setVerticalSpacing(SPACE["sm"])
        self._rows = 0
        self._cols = 0
        self._pending_width = 0
        self._scheduled = False
        self._scheduler = _scheduler(self, self._deferred_relayout)
        for w in widgets:
            self.add(w)
        self._relayout(force=True)      # repli immédiat : les enfants existent

    def add(self, widget, stretch: bool = False):
        self._items.append(widget)
        if stretch:
            self._grid.setColumnStretch(len(self._items), 1)
        return widget

    def add_stretch(self):
        self._items.append(None)        # sentinelle : pousse à gauche
        self._relayout(force=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._pending_width = event.size().width()
        self._scheduler.start()

    def _deferred_relayout(self) -> None:
        self._scheduled = False
        self._relayout(self._pending_width)

    def _relayout(self, width: int = None, force: bool = False) -> None:
        """Recalcule la grille : colonnes de largeur uniforme (aucun débordement).

        Une colonne par bouton tant que ça tient, sinon on regroupe : la
        largeur de colonne est celle du plus large bouton, ce qui garantit que
        la rangée ne dépasse jamais la largeur disponible.
        """
        width = self.width() if width is None else width
        widgets = [w for w in self._items if w is not None]
        if not widgets:
            return
        if width <= 0:
            width = sum(w.sizeHint().width() for w in widgets) + \
                SPACE["sm"] * (len(widgets) - 1)
        cell = max(w.sizeHint().width() for w in widgets)
        step = cell + SPACE["sm"]
        cols = max(1, int((width + SPACE["sm"]) // step)) if step else 1
        cols = min(cols, len(widgets))
        rows = -(-len(widgets) // cols)
        if not force and rows == self._rows and cols == self._cols:
            return
        self._rows, self._cols = rows, cols
        for i in reversed(range(self._grid.count())):
            item = self._grid.takeAt(i)
            if item and item.widget():
                item.widget().setParent(self)
        index = 0
        for widget in self._items:
            if widget is None:
                self._grid.setColumnStretch(self._cols, 1)
                continue
            self._grid.addWidget(widget, index // self._cols, index % self._cols)
            index += 1
        for col in range(self._cols):
            self._grid.setColumnStretch(col, 0)
        _settle(self)


# ═══════════════════════════════════════════════════════════════════════════
#  Deux colonnes qui s'empilent
# ═══════════════════════════════════════════════════════════════════════════

class TwoColumns(QWidget):
    """Deux panneaux côte à côte, empilés quand la largeur manque.

    À 960 px de large, deux colonnes de formulaire deviennent illisibles : sous
    le seuil, les panneaux passent l'un sous l'autre (``QGridLayout``, donc
    aucun positionnement absolu). Les proportions sont données par des
    facteurs de stretch équirépartis.
    """

    def __init__(self, left: QWidget, right: QWidget, stretch=(3, 2),
                 breakpoint: int = None, parent=None):
        super().__init__(parent)
        self._left, self._right = left, right
        self._stretch = stretch
        self._breakpoint = breakpoint or LAYOUT["columns_breakpoint"]
        self._stacked = None
        self._pending_width = 0
        self._scheduler = _scheduler(self, self._deferred_relayout)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(LAYOUT["gap"])
        self._grid.setVerticalSpacing(LAYOUT["gap"])
        self._apply(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._pending_width = self._available_width()
        self._scheduler.start()

    def _available_width(self) -> int:
        """Largeur utile : celle du conteneur, pas la largeur minimale imposée.

        Dans une zone défilante, ce widget est étiré jusqu'à sa largeur minimale
        (les deux colonnes côte à côte) : seule la largeur de la vue indique la
        place réellement disponible.
        """
        width = self.width()
        parent = self.parentWidget()
        if parent is not None and parent.width() > 0:
            width = min(width or parent.width(), parent.width())
        return width or self._pending_width

    def _deferred_relayout(self) -> None:
        self._apply(self._pending_width < self._breakpoint)

    def _apply(self, stacked: bool) -> None:
        if stacked == self._stacked:
            return
        self._stacked = stacked
        self._grid.addWidget(self._left, 0, 0)
        if stacked:
            self._grid.addWidget(self._right, 1, 0)
            self._grid.setColumnStretch(0, 1)
            self._grid.setColumnStretch(1, 0)
            self._grid.setRowStretch(0, 0)
            self._grid.setRowStretch(1, 0)
        else:
            self._grid.addWidget(self._right, 0, 1)
            self._grid.setColumnStretch(0, self._stretch[0])
            self._grid.setColumnStretch(1, self._stretch[1])
            self._grid.setRowStretch(0, 1)
        _settle(self)
