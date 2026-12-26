"""Compatibilité : les écrans ont déménagé dans `ui.views` (sept. 2026).

Ce paquet ne sert plus qu'à ne pas casser les imports historiques.
"""
from ui.views import (CardList, DownloadsPage, ExtensionPage, FloatWindow,
                      HistoryPage, SettingsPage, SocialMediaPage, YouTubePage)

__all__ = ["CardList", "DownloadsPage", "ExtensionPage", "FloatWindow",
           "HistoryPage", "SettingsPage", "SocialMediaPage", "YouTubePage"]
