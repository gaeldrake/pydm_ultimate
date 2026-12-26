"""Compatibilité : les widgets partagés vivent désormais dans `ui.components`.

Ce module ne contient plus de construction d'interface : il ré-exporte l'API
historique (`make_btn`, `StatusBadge`, `DropZone`, `DownloadCard`, …) pour ne
rien casser dans le reste du code ni dans les tests.
"""
import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from models import DownloadItem
from ui.components.badges import StatusPill, status_color
from ui.components.buttons import button, icon_button
from ui.components.card import DownloadCard, category_glyph
from ui.components.dropzone import DropZone, urls_from_mime

# Alias historiques
StatusBadge = StatusPill
_status_color = status_color


def make_btn(text, obj_name="btn_secondary", callback=None, parent=None, tip=""):
    """Ancienne signature conservée : (texte, nom d'objet QSS, callback…)."""
    kind = {
        "btn_primary": "primary", "btn_secondary": "secondary",
        "btn_ghost": "ghost", "btn_nav": "ghost", "btn_danger": "danger",
        "btn_success": "success", "btn_icon": "ghost",
    }.get(obj_name, "secondary")
    btn = button(text, kind, callback, parent, tip)
    if obj_name not in ("btn_primary", "btn_secondary", "btn_danger", "btn_success"):
        btn.setObjectName(obj_name)          # nav_item, btn_card, btn_icon…
    return btn


# ── Ouverture de fichiers / dossiers ────────────────────────────────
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


__all__ = [
    "make_btn", "button", "icon_button", "StatusBadge", "StatusPill", "DropZone",
    "DownloadCard", "urls_from_mime", "category_glyph", "item_folder",
    "open_item_folder", "open_item_file", "_status_color",
]
