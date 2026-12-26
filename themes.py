"""Compatibilité : le design system vit dans ``theme.py``.

Ce module ne définit rien : il relaie chaque attribut vers ``theme`` (PEP 562),
y compris ``CURRENT_THEME`` qui reste donc toujours à jour. Les anciens imports
``import themes`` / ``from themes import build_stylesheet`` continuent de
fonctionner ; écrire ``themes.CURRENT_THEME`` ne sert à rien (écrire dans le
module ``theme``).
"""
import theme as _theme


def __getattr__(name):
    return getattr(_theme, name)


def __dir__():
    return dir(_theme)
