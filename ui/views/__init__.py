"""Écrans (vues) de l'application — construction d'interface uniquement.

Les vues n'implémentent aucune logique métier : elles appellent les API
publiques de `DownloadManager`, `ConfigManager` et des services.
"""
from ui.views.card_list import CardList
from ui.views.downloads import DownloadsPage
from ui.views.extension import ExtensionPage
from ui.views.float_window import FloatWindow
from ui.views.history import HistoryPage
from ui.views.settings import SettingsPage
from ui.views.social import SocialMediaPage
from ui.views.youtube import YouTubePage

__all__ = ["CardList", "DownloadsPage", "ExtensionPage", "FloatWindow",
           "HistoryPage", "SettingsPage", "SocialMediaPage", "YouTubePage"]
