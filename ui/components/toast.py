"""Notifications non bloquantes empilées en bas à droite (remplace la barre d'état)."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QVBoxLayout, QWidget)

from theme import DURATION, HEIGHT, SPACE, T, icon
from ui.components.buttons import icon_button

MAX_VISIBLE = 4
LIFETIME_MS = 5000


class Toast(QFrame):
    def __init__(self, title: str, text: str = "", kind: str = "info", parent=None):
        super().__init__(parent)
        self.setObjectName(f"toast_{kind}" if kind in
                           ("success", "error", "warning", "info") else "toast")
        self.setMinimumWidth(300)
        self.setMaximumWidth(420)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 8, 10)
        row.setSpacing(SPACE['sm'] + 2)

        glyph = {
            "success": ("check", T("success")),
            "error": ("alert", T("error")),
            "warning": ("alert", T("warning")),
        }.get(kind, ("inbox", T("info")))
        ic = QLabel()
        ic.setPixmap(icon(glyph[0], glyph[1], HEIGHT["icon"]).pixmap(
            HEIGHT["icon"], HEIGHT["icon"]))
        ic.setFixedWidth(HEIGHT["icon"] + SPACE["xs"])
        row.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)

        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(SPACE['xs'] // 2)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("toast_title")
        self.title_lbl.setWordWrap(True)
        texts.addWidget(self.title_lbl)
        self.text_lbl = QLabel(text)
        self.text_lbl.setObjectName("toast_text")
        self.text_lbl.setWordWrap(True)
        self.text_lbl.setVisible(bool(text))
        texts.addWidget(self.text_lbl)
        row.addLayout(texts, 1)

        close = icon_button("x", self.dismiss, self, tip="Fermer la notification", size=24)
        row.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)

        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(DURATION["base"])
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        self._timer.start(LIFETIME_MS)

    def show_animated(self):
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def dismiss(self):
        self._timer.stop()
        self._anim.stop()
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self._after_fade)
        self._anim.start()

    def _after_fade(self):
        try:
            self._anim.finished.disconnect(self._after_fade)
        except (RuntimeError, TypeError):
            pass
        parent = self.parent()
        self.setParent(None)
        self.deleteLater()
        if isinstance(parent, ToastCenter):
            QTimer.singleShot(0, parent.relayout)


class ToastCenter(QWidget):
    """Conteneur transparent, ancré en bas à droite de la fenêtre hôte."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._host = host
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setObjectName("toast_layer")
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(SPACE['sm'])
        self._lay.addStretch(1)
        self._toasts = []
        self.hide()

    def notify(self, title: str, text: str = "", kind: str = "info") -> None:
        if len(self._toasts) >= MAX_VISIBLE:
            oldest = self._toasts.pop(0)
            oldest.dismiss()
        toast = Toast(title, text, kind, self)
        self._toasts.append(toast)
        self._lay.addWidget(toast, 0, Qt.AlignmentFlag.AlignRight)
        toast.destroyed.connect(lambda *_: self._forget(toast))
        self.show()
        self.raise_()
        self.relayout()
        toast.show_animated()
        # La hauteur réelle n'est connue qu'une fois les libellés repliés :
        # on recalcule au tour suivant de la boucle d'événements.
        QTimer.singleShot(0, self.relayout)

    def _forget(self, toast):
        try:                              # le conteneur peut déjà être détruit
            if toast in self._toasts:
                self._toasts.remove(toast)
            if not self._toasts:
                self.hide()
        except RuntimeError:
            pass

    def relayout(self) -> None:
        """Ancre la pile en bas à droite, au-dessus de la barre de statut."""
        if not self._host:
            return
        try:
            host_w = self._host.width()
            host_h = self._host.height()
        except RuntimeError:               # fenêtre en cours de destruction
            return
        bottom = 16
        status = getattr(self._host, "statusBar", None)
        if callable(status):
            try:
                bar = status()
                if bar is not None and bar.isVisible():
                    bottom += bar.height()
            except RuntimeError:
                pass
        width = min(420, max(300, host_w - 48))
        for toast in self._toasts:
            toast.setFixedWidth(width)      # largeur connue AVANT le calcul de hauteur
        self._lay.invalidate()
        self._lay.activate()
        height = max(self._lay.sizeHint().height(), 60)
        self.setGeometry(host_w - width - 24, max(16, host_h - height - bottom),
                         width, height)
        try:
            self.raise_()
        except RuntimeError:
            pass

