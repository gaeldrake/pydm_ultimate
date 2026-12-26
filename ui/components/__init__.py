"""Composants d'interface réutilisables (aucune logique métier).

Chaque module ne dépend que de `themes` (tokens + QSS + icônes), de PySide6
et — pour la carte de téléchargement — des modèles/utilitaires partagés.
"""
from ui.components.badges import Chip, StatusPill, status_color
from ui.components.buttons import button, icon_button
from ui.components.controls import (ActionRow, CardGrid, KpiTile, Switch,
                                     TwoColumns, kpi_row)
from ui.components.card import DownloadCard, category_glyph
from ui.components.dropzone import DropZone, urls_from_mime
from ui.components.empty_state import EmptyState
from ui.components.fields import (PathField, SearchField, SelectField, UrlBar,
                                  form_layout)
from ui.components.header import PageHeader
from ui.components.sidebar import nav_item, section_label, service_row
from ui.components.toast import ToastCenter

__all__ = [
    "Chip", "StatusPill", "button", "icon_button", "DownloadCard",
    "category_glyph", "status_color", "DropZone", "urls_from_mime",
    "EmptyState", "PathField", "SearchField", "SelectField", "UrlBar",
    "form_layout", "Switch", "KpiTile", "CardGrid", "kpi_row", "ActionRow", "TwoColumns",
    "PageHeader", "nav_item", "section_label", "service_row", "ToastCenter",
]
