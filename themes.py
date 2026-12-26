"""PyDM Ultimate — design system.

Trois couches, dans ce seul module pour éviter tout import circulaire :

1. **Tokens** — palette (3 presets), typographie, espacement 8 px, rayons,
   durées. `THEMES[key][role]` reste l'API historique utilisée par `T()`.
2. **Feuille de style** — `build_stylesheet(key)` produit l'unique QSS de
   l'application. Tous les états (survol, focus, pressé, désactivé, coché,
   sélectionné, vide) y sont définis : aucun widget ne code de style en ligne.
3. **Icônes** — jeu unique de glyphes vectoriels dessinés par `QPainter`
   (`icon("download", size=20)`), recolorés avec le thème, avec cache.

Règles de conception
--------------------
* Un seul accent (`accent`), des neutres, quatre couleurs d'état.
* Grille de 8 px (valeurs 4/8/12/16/24/32/48), rayons cohérents 6/8/12/16.
* Contrastes vérifiés : texte ≥ 4.5:1 sur toutes les surfaces, blanc sur
  `accent` ≥ 4.8:1 (l'ancien accent rouge plafonnait à 3.34:1).
* Le focus clavier est TOUJOURS visible (anneau 2 px) — c'était absent.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QIcon, QPainter, QPainterPath, QPen,
                           QPixmap)

# ═══════════════════════════════════════════════════════════════════════════
#  1. Palettes
# ═══════════════════════════════════════════════════════════════════════════

THEMES = {
    # ── Midnight (défaut) — noir bleuté, accent indigo ───────────────
    "midnight": {
        "name": "Midnight",
        "dark": True,
        "bg0": "#070A11", "bg1": "#0B0F17", "bg2": "#11161F",
        "bg3": "#161C27", "bg4": "#1E2634", "bg5": "#27303F",
        "border": "#232B3A", "border_strong": "#33415A",
        "accent": "#4F46E5", "accent2": "#6366F1",
        "accent_text": "#FFFFFF",
        "success": "#34D399", "warning": "#FBBF24",
        "error": "#F87171", "info": "#60A5FA",
        "text0": "#F2F6FC", "text1": "#CBD5E1",
        "text2": "#94A3B8", "text3": "#7C8AA0",
        "video": "#818CF8", "audio": "#60A5FA", "playlist": "#A78BFA",
    },
    # ── Ocean — surfaces bleu nuit, MÊME accent (un seul accent) ─────
    "ocean": {
        "name": "Ocean",
        "dark": True,
        "bg0": "#050B15", "bg1": "#091120", "bg2": "#0D1830",
        "bg3": "#122040", "bg4": "#182A52", "bg5": "#213866",
        "border": "#1D3054", "border_strong": "#2B4574",
        "accent": "#4F46E5", "accent2": "#6366F1",
        "accent_text": "#FFFFFF",
        "success": "#2DD4BF", "warning": "#FBBF24",
        "error": "#FB7185", "info": "#38BDF8",
        "text0": "#F1F5FB", "text1": "#C7D3E3",
        "text2": "#94A6C0", "text3": "#7B8CA8",
        "video": "#818CF8", "audio": "#38BDF8", "playlist": "#A78BFA",
    },
    # ── Light — papier froid, accent indigo foncé (AA sur blanc) ─────
    "light": {
        "name": "Light",
        "dark": False,
        "bg0": "#E9EDF4", "bg1": "#F7F9FC", "bg2": "#FFFFFF",
        "bg3": "#F1F4F9", "bg4": "#E4E9F2", "bg5": "#D8DFEA",
        "border": "#D7DEE9", "border_strong": "#B9C4D4",
        "accent": "#4338CA", "accent2": "#4F46E5",
        "accent_text": "#FFFFFF",
        "success": "#047857", "warning": "#B45309",
        "error": "#B91C1C", "info": "#1D4ED8",
        "text0": "#0F172A", "text1": "#334155",
        "text2": "#52627A", "text3": "#64748B",
        "video": "#4338CA", "audio": "#1D4ED8", "playlist": "#6D28D9",
    },
}

CURRENT_THEME = "midnight"
DEFAULT_THEME = "midnight"


def T(key: str, fallback: str = None) -> str:
    """Couleur du thème courant, repli sur midnight puis `#000000`."""
    if fallback is None:
        fallback = THEMES[DEFAULT_THEME].get(key, "#000000")
    return THEMES.get(CURRENT_THEME, THEMES[DEFAULT_THEME]).get(key, fallback)


def theme(key: str) -> dict:
    return THEMES.get(key, THEMES[DEFAULT_THEME])


def theme_display_name(theme_key: str) -> str:
    return THEMES.get(theme_key, THEMES[DEFAULT_THEME])["name"]


def alpha(color: str, a: float) -> str:
    """`#RRGGBB` + opacité → `rgba(...)`.

    (Qt lit `#RRGGBBAA` comme `#AARRGGBB` : on ne l'utilise donc jamais.)
    """
    c = (color or "").lstrip("#")
    if len(c) != 6:
        return color
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except ValueError:
        return color
    return f"rgba({r},{g},{b},{a})"


# ═══════════════════════════════════════════════════════════════════════════
#  2. Tokens (typographie, espacement, rayons, durées)
# ═══════════════════════════════════════════════════════════════════════════

FONT_STACK = ("'Inter', 'Segoe UI Variable Text', 'Segoe UI', 'SF Pro Text', "
              "'Ubuntu', system-ui, sans-serif")
MONO_STACK = ("'JetBrains Mono', 'Cascadia Mono', 'SF Mono', 'DejaVu Sans Mono', "
              "monospace")

# Échelle typographique (px)
FONT_DISPLAY = 24      # titre de page
FONT_H1      = 18      # en-tête de section / logo
FONT_TITLE   = 15      # nom de fichier, carte
FONT_BODY    = 13      # texte courant
FONT_CAPTION = 11      # étiquettes, métadonnées
FONT_MICRO   = 10      # badges minuscules

# Grille d'espacement (multiples de 4, base 8)
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "2xl": 32, "3xl": 48}
# Rayons
RADIUS = {"sm": 6, "md": 8, "lg": 12, "xl": 16, "pill": 999}
# Hauteurs de contrôle
HEIGHT = {"compact": 28, "field": 34, "button": 36, "nav": 40, "header": 64}
# Durées d'animation (ms)
DURATION = {"fast": 120, "base": 180, "slow": 260}


# ═══════════════════════════════════════════════════════════════════════════
#  3. Feuille de style unique
# ═══════════════════════════════════════════════════════════════════════════

# ── Assets SVG des sous-contrôles (flèches, coche, pastille) ───────────────
# QSS ne sait pas dessiner un triangle ni une coche : on écrit de minuscules
# SVG dans un dossier temporaire (jamais dans le dépôt) et on les référence
# par `url(...)`. Le nom du fichier porte la couleur → un cache par couleur.

_ASSET_DIR = Path(tempfile.gettempdir()) / "pydm-ui-assets"

_SVG_CHECK = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
              '<path d="M5 12.5l4.8 4.8L19 6.6" fill="none" stroke="{c}" '
              'stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
_SVG_CHEVRON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                '<path d="M6 9.5l6 6 6-6" fill="none" stroke="{c}" stroke-width="2.6" '
                'stroke-linecap="round" stroke-linejoin="round"/></svg>')
_SVG_CARET = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
              '<path d="M5 15l7-7 7 7" fill="none" stroke="{c}" stroke-width="3" '
              'stroke-linecap="round" stroke-linejoin="round"/></svg>')
_SVG_DOT = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            '<circle cx="12" cy="12" r="5" fill="{c}"/></svg>')


def _asset(svg: str, color: str, tag: str) -> str:
    """Écrit le SVG (si besoin) et renvoie un chemin `url()` utilisable en QSS."""
    name = f"{tag}_{color.lstrip('#').lower()}.svg"
    path = _ASSET_DIR / name
    try:
        _ASSET_DIR.mkdir(parents=True, exist_ok=True)
        wanted = svg.format(c=color)
        if not path.exists() or path.read_text(encoding="utf-8") != wanted:
            path.write_text(wanted, encoding="utf-8")
    except OSError:
        return "none"
    return f"url({path.as_posix()})"


def build_stylesheet(theme_key: str = None) -> str:
    """QSS complet pour un preset. Aucun style ne doit rester en ligne."""
    t = theme(theme_key or CURRENT_THEME)
    a = t["accent"]
    bd, bds = t["border"], t["border_strong"]
    ring = t["text0"]                        # anneau de focus (contraste max)
    soft = alpha(a, 0.16)
    chev = _asset(_SVG_CHEVRON, t["text2"], "chevron")
    caret = _asset(_SVG_CARET, t["text2"], "caret")
    check = _asset(_SVG_CHECK, t["accent_text"], "check")
    dot = _asset(_SVG_DOT, t["accent_text"], "dot")
    return f"""
/* ── Base ─────────────────────────────────────────────────────────── */
* {{ outline: 0; }}
QWidget {{
    background-color: {t['bg1']};
    color: {t['text1']};
    font-family: {FONT_STACK};
    font-size: {FONT_BODY}px;
    selection-background-color: {a};
    selection-color: {t['accent_text']};
}}
QMainWindow, QDialog {{ background-color: {t['bg0']}; }}
QLabel, QCheckBox, QRadioButton, QGroupBox {{ background: transparent; }}
QToolTip {{
    background-color: {t['bg3']}; color: {t['text0']};
    border: 1px solid {bds}; border-radius: {RADIUS['sm']}px;
    padding: 6px 10px; font-size: {FONT_CAPTION}px;
}}
QStatusBar {{
    background: {t['bg0']}; color: {t['text2']};
    border-top: 1px solid {bd}; font-size: {FONT_CAPTION}px;
}}
QStatusBar::item {{ border: none; }}

/* ── Rangées / panneaux / cartes ──────────────────────────────────── */
#page {{ background: {t['bg1']}; }}
#toolbar {{
    background: {t['bg1']};
    border-bottom: 1px solid {bd};
}}
#panel, #hero {{
    background: {t['bg2']};
    border: 1px solid {bd};
    border-radius: {RADIUS['lg']}px;
}}
#hero {{ border-radius: {RADIUS['xl']}px; }}
#card {{
    background: {t['bg2']};
    border: 1px solid {bd};
    border-radius: {RADIUS['lg']}px;
}}
#card:hover, #card_hover:hover {{
    background: {t['bg3']};
    border-color: {bds};
}}
#download_card {{
    background: {t['bg2']};
    border: 1px solid {bd};
    border-radius: {RADIUS['lg']}px;
}}
#download_card:hover {{ background: {t['bg3']}; border-color: {bds}; }}
#sep {{ background: {bd}; border: none; max-height: 1px; min-height: 1px; }}

/* ── Titres & textes ──────────────────────────────────────────────── */
#page_title {{
    font-size: {FONT_DISPLAY}px; font-weight: 700;
    color: {t['text0']}; letter-spacing: -0.4px;
}}
#page_subtitle {{ font-size: {FONT_CAPTION}px; color: {t['text2']}; }}
#section_label {{
    font-size: {FONT_CAPTION}px; font-weight: 700; color: {t['text2']};
    letter-spacing: 0.8px;
}}
#label_title {{ font-size: {FONT_TITLE}px; font-weight: 600; color: {t['text0']}; }}
#label_body {{ font-size: {FONT_BODY}px; color: {t['text1']}; }}
#label_meta {{ font-size: {FONT_CAPTION}px; color: {t['text2']}; }}
#label_mono {{
    font-family: {MONO_STACK}; font-size: {FONT_CAPTION}px;
    font-weight: 600; color: {t['text2']};
}}
#logo_badge {{
    background: {a}; color: {t['accent_text']};
    border-radius: {RADIUS['md']}px;
}}
#logo_title {{
    font-size: {FONT_H1}px; font-weight: 800; color: {t['text0']};
    letter-spacing: -0.4px;
}}
#logo_sub {{
    font-size: {FONT_MICRO}px; font-weight: 700; color: {a};
    letter-spacing: 1.6px;
}}
#hint {{ color: {t['text3']}; font-size: {FONT_CAPTION}px; }}
#toast_layer {{ background: transparent; }}
#empty_hint {{
    background: {t['bg2']}; border: 1px dashed {bds};
    border-radius: {RADIUS['lg']}px; color: {t['text2']};
    font-size: {FONT_CAPTION}px;
}}

/* ── Champs ───────────────────────────────────────────────────────── */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {t['bg3']};
    border: 1px solid {bd};
    border-radius: {RADIUS['md']}px;
    padding: 0 12px;
    min-height: {HEIGHT['field']}px;
    color: {t['text0']};
}}
QPlainTextEdit, QTextEdit {{ padding: 8px 10px; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{
    border-color: {bds}; background: {t['bg4']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {a};
    background: {t['bg2']};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QPlainTextEdit:disabled {{
    color: {t['text3']}; background: {t['bg2']}; border-color: {bd};
}}
QLineEdit[invalid="true"] {{ border: 1px solid {t['error']}; }}
QLineEdit[valid="true"] {{ border: 1px solid {t['success']}; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{
    border: none; width: 26px; subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{ image: {chev}; width: 11px; height: 11px; }}
QComboBox::down-arrow:disabled {{ image: none; }}
QComboBox:on {{ border-color: {a}; }}
QComboBox QAbstractItemView {{
    background: {t['bg2']}; color: {t['text1']};
    border: 1px solid {bds}; border-radius: {RADIUS['md']}px;
    padding: 4px; outline: 0;
    selection-background-color: {soft};
    selection-color: {t['text0']};
}}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 2px 8px; border-radius: 6px; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right;
    width: 22px; height: 50%; border: none; border-left: 1px solid {bd};
    background: transparent; border-top-right-radius: {RADIUS['md']}px;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right;
    width: 22px; height: 50%; border: none; border-left: 1px solid {bd};
    background: transparent; border-bottom-right-radius: {RADIUS['md']}px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background: {t['bg5']};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: {caret}; width: 10px; height: 10px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: {chev}; width: 10px; height: 10px;
}}
QCheckBox, QRadioButton {{ spacing: 8px; color: {t['text1']}; min-height: 24px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 18px; height: 18px;
    border: 1px solid {bds}; background: {t['bg3']};
    border-radius: {RADIUS['sm']}px;
}}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {a}; }}
QCheckBox::indicator:checked {{
    background: {a}; border-color: {a}; image: {check};
}}
QRadioButton::indicator:checked {{
    background: {a}; border-color: {a}; image: {dot};
}}
QCheckBox::indicator:checked:hover, QRadioButton::indicator:checked:hover {{
    background: {t['accent2']}; border-color: {t['accent2']};
}}
QCheckBox::indicator:checked:disabled {{
    background: {t['bg5']}; border-color: {bds}; image: none;
}}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
    outline: none; border: 2px solid {ring};
}}
QCheckBox:disabled, QRadioButton:disabled {{ color: {t['text3']}; }}
QCheckBox::indicator:disabled {{ background: {t['bg2']}; border-color: {bd}; }}

/* ── Boutons ──────────────────────────────────────────────────────── */
QPushButton {{
    border-radius: {RADIUS['md']}px;
    padding: 0 16px;
    min-height: {HEIGHT['button']}px;
    font-weight: 600;
    font-size: {FONT_BODY}px;
}}
QPushButton:focus {{ border: 2px solid {ring}; }}
QPushButton:disabled {{ color: {t['text3']}; }}
#btn_primary {{
    background: {a}; color: {t['accent_text']};
    border: 2px solid transparent;
}}
#btn_primary:hover {{ background: {t['accent2']}; }}
#btn_primary:pressed {{ background: {alpha(a, 0.86)}; }}
#btn_primary:disabled {{ background: {t['bg4']}; color: {t['text3']}; }}
#btn_primary:focus {{ border-color: {ring}; }}
#btn_secondary {{
    background: {t['bg3']}; color: {t['text1']};
    border: 2px solid transparent;
}}
#btn_secondary:hover {{ background: {t['bg4']}; color: {t['text0']}; }}
#btn_secondary:pressed {{ background: {t['bg5']}; }}
#btn_secondary:focus {{ border-color: {a}; }}
#btn_secondary:disabled {{ background: {t['bg2']}; color: {t['text3']}; }}
#btn_ghost {{
    background: transparent; color: {t['text2']};
    border: 2px solid transparent; font-weight: 500;
}}
#btn_ghost:hover {{ background: {t['bg3']}; color: {t['text0']}; }}
#btn_ghost:focus {{ border-color: {a}; }}
#btn_danger {{
    background: transparent; color: {t['error']};
    border: 2px solid transparent;
}}
#btn_danger:hover {{ background: {alpha(t['error'], 0.14)}; border-color: {alpha(t['error'], 0.4)}; }}
#btn_danger:focus {{ border-color: {t['error']}; }}
#btn_success {{
    background: {t['success']}; color: {t['bg0']};
    border: 2px solid transparent;
}}
#btn_success:hover {{ background: {alpha(t['success'], 0.86)}; }}
#btn_success:focus {{ border-color: {ring}; }}
#btn_icon {{
    background: transparent; color: {t['text2']};
    border: 2px solid transparent; border-radius: {RADIUS['sm']}px;
    padding: 0; min-height: {HEIGHT['compact']}px; min-width: {HEIGHT['compact']}px;
}}
#btn_icon:hover {{ background: {t['bg3']}; color: {t['text0']}; }}
#btn_icon:focus {{ border-color: {a}; }}
#btn_icon:pressed {{ background: {t['bg4']}; }}
#btn_card {{
    background: {t['bg3']}; color: {t['text1']};
    border: 2px solid transparent; border-radius: {RADIUS['sm']}px;
    padding: 0 10px; min-height: 26px;
    font-size: {FONT_CAPTION}px; font-weight: 600;
}}
#btn_card:hover {{ background: {t['bg4']}; color: {t['text0']}; }}
#btn_card:focus {{ border-color: {a}; }}
#btn_card_danger {{
    background: transparent; color: {t['error']};
    border: 2px solid transparent; border-radius: {RADIUS['sm']}px;
    padding: 0 10px; min-height: 26px;
    font-size: {FONT_CAPTION}px; font-weight: 600;
}}
#btn_card_danger:hover {{ background: {alpha(t['error'], 0.14)}; }}
#btn_card_danger:focus {{ border-color: {t['error']}; }}

/* ── Barre latérale / navigation ──────────────────────────────────── */
#sidebar {{
    background: {t['bg0']};
    border-right: 1px solid {bd};
}}
#nav_item {{
    background: transparent; color: {t['text2']};
    border: 2px solid transparent; border-radius: {RADIUS['md']}px;
    padding: 0 12px; min-height: {HEIGHT['nav']}px;
    text-align: left; font-weight: 500; font-size: {FONT_BODY}px;
}}
#nav_item:hover {{ background: {t['bg2']}; color: {t['text0']}; }}
#nav_item:focus {{ border-color: {a}; }}
#nav_item_active {{
    background: {soft}; color: {t['text0']};
    border: 2px solid {alpha(a, 0.55)}; border-radius: {RADIUS['md']}px;
    padding: 0 12px; min-height: {HEIGHT['nav']}px;
    text-align: left; font-weight: 600; font-size: {FONT_BODY}px;
}}
#nav_item_active:focus {{ border-color: {t['accent2']}; }}
#nav_count {{
    background: {t['bg4']}; color: {t['text1']};
    border-radius: 9px; padding: 0 6px;
    font-size: {FONT_MICRO}px; font-weight: 700; min-width: 16px;
}}
#service_dot_on {{ color: {t['success']}; font-size: {FONT_CAPTION}px; }}
#service_dot_off {{ color: {t['text3']}; font-size: {FONT_CAPTION}px; }}
#service_dot_warn {{ color: {t['warning']}; font-size: {FONT_CAPTION}px; }}

/* ── Onglets ──────────────────────────────────────────────────────── */
QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {t['text2']};
    padding: 8px 16px; margin-right: 4px;
    border: 2px solid transparent; border-radius: {RADIUS['md']}px;
    font-weight: 600; font-size: {FONT_BODY}px;
}}
QTabBar::tab:hover {{ background: {t['bg2']}; color: {t['text0']}; }}
QTabBar::tab:selected {{
    background: {soft}; color: {t['text0']};
    border-color: {alpha(a, 0.55)};
}}
QTabBar::tab:focus {{ border-color: {a}; }}

/* ── Progression ──────────────────────────────────────────────────── */
QProgressBar {{
    background: {t['bg4']}; border: none; border-radius: 3px;
    height: 6px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {a}; border-radius: 3px; }}
#progress_info::chunk {{ background: {t['info']}; }}
#progress_success::chunk {{ background: {t['success']}; }}
#progress_warning::chunk {{ background: {t['warning']}; }}
#progress_error::chunk {{ background: {t['error']}; }}
#progress_idle::chunk {{ background: {t['text3']}; }}
#progress_thin {{ height: 4px; border-radius: 2px; }}
#progress_hero {{ height: 6px; }}

/* ── Tableaux & listes ────────────────────────────────────────────── */
QTableWidget, QTableView {{
    background: {t['bg2']};
    border: 1px solid {bd};
    border-radius: {RADIUS['lg']}px;
    gridline-color: transparent;
    alternate-background-color: {t['bg2']};
    selection-background-color: {soft};
    selection-color: {t['text0']};
}}
QHeaderView::section {{
    background: {t['bg3']}; color: {t['text2']};
    border: none; border-bottom: 1px solid {bd};
    padding: 10px 8px;
    font-size: {FONT_CAPTION}px; font-weight: 700;
}}
QHeaderView::section:hover {{ color: {t['text0']}; }}
QTableWidget::item {{ padding: 8px; border: none; }}
QTableWidget::item:hover {{ background: {t['bg3']}; }}
QTableWidget::item:selected {{ background: {soft}; color: {t['text0']}; }}
QTableCornerButton::section {{ background: {t['bg3']}; border: none; }}
QListWidget {{
    background: {t['bg2']}; border: 1px solid {bd};
    border-radius: {RADIUS['lg']}px; padding: 4px; color: {t['text1']};
}}
QListWidget::item {{ padding: 6px 8px; border-radius: {RADIUS['sm']}px; }}
QListWidget::item:hover {{ background: {t['bg3']}; }}
QListWidget::item:selected {{ background: {soft}; color: {t['text0']}; }}

/* ── Barres de défilement ─────────────────────────────────────────── */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {t['bg5']}; border-radius: 4px; min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: {bds}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {t['bg5']}; border-radius: 4px; min-width: 32px;
}}
QScrollBar::handle:horizontal:hover {{ background: {bds}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}

/* ── Menus ────────────────────────────────────────────────────────── */
QMenu {{
    background: {t['bg2']}; color: {t['text1']};
    border: 1px solid {bds}; border-radius: {RADIUS['md']}px; padding: 6px;
}}
QMenu::item {{
    padding: 8px 18px 8px 14px; border-radius: {RADIUS['sm']}px;
}}
QMenu::item:selected {{ background: {soft}; color: {t['text0']}; }}
QMenu::item:disabled {{ color: {t['text3']}; }}
QMenu::separator {{ height: 1px; background: {bd}; margin: 6px 8px; }}

/* ── Pastilles d'état ─────────────────────────────────────────────── */
#pill_success, #pill_warning, #pill_error, #pill_info, #pill_idle, #pill_playlist {{
    border-radius: 9px; padding: 1px 9px;
    font-size: {FONT_MICRO}px; font-weight: 700;
}}
#pill_success {{ color: {t['success']}; background: {alpha(t['success'], 0.14)}; border: 1px solid {alpha(t['success'], 0.34)}; }}
#pill_warning {{ color: {t['warning']}; background: {alpha(t['warning'], 0.14)}; border: 1px solid {alpha(t['warning'], 0.34)}; }}
#pill_error {{ color: {t['error']}; background: {alpha(t['error'], 0.14)}; border: 1px solid {alpha(t['error'], 0.34)}; }}
#pill_info {{ color: {t['info']}; background: {alpha(t['info'], 0.14)}; border: 1px solid {alpha(t['info'], 0.34)}; }}
#pill_idle {{ color: {t['text2']}; background: {t['bg3']}; border: 1px solid {bd}; }}
#pill_playlist {{ color: {t['playlist']}; background: {alpha(t['playlist'], 0.14)}; border: 1px solid {alpha(t['playlist'], 0.34)}; }}
#chip {{
    background: {t['bg3']}; color: {t['text2']};
    border: 1px solid {bd}; border-radius: {RADIUS['sm']}px;
    padding: 2px 8px; font-size: {FONT_MICRO}px; font-weight: 600;
}}

/* ── Messages de carte ────────────────────────────────────────────── */
#msg_error {{ color: {t['error']}; font-size: {FONT_CAPTION}px; }}
#msg_warning {{ color: {t['warning']}; font-size: {FONT_CAPTION}px; }}
#msg_info {{ color: {t['text2']}; font-size: {FONT_CAPTION}px; }}
#msg_success {{ color: {t['success']}; font-size: {FONT_CAPTION}px; }}

/* ── Barre d'URL (action principale) ──────────────────────────────── */
#url_bar {{
    background: {t['bg2']};
    border: 1px solid {bd};
    border-radius: {RADIUS['md']}px;
    padding: 0 14px;
    min-height: 42px;
    font-size: {FONT_TITLE}px;
    color: {t['text0']};
}}
#url_bar:hover {{ border-color: {bds}; }}
#url_bar:focus {{ border: 2px solid {a}; }}

/* ── Zone de dépôt ────────────────────────────────────────────────── */
#drop_zone {{
    background: {t['bg2']};
    border: 1px dashed {bds};
    border-radius: {RADIUS['lg']}px;
    color: {t['text3']};
    font-size: {FONT_CAPTION}px; font-weight: 600;
    min-height: 56px;
}}
#drop_zone_active {{
    background: {soft};
    border: 1px dashed {a};
    border-radius: {RADIUS['lg']}px;
    color: {a};
    font-size: {FONT_CAPTION}px; font-weight: 700;
    min-height: 56px;
}}

/* ── État vide ────────────────────────────────────────────────────── */
#empty_state {{
    background: {t['bg2']};
    border: 1px dashed {bd};
    border-radius: {RADIUS['xl']}px;
}}
#empty_title {{ font-size: {FONT_TITLE}px; font-weight: 700; color: {t['text0']}; }}
#empty_text {{ font-size: {FONT_BODY}px; color: {t['text2']}; }}

/* ── Notifications (toasts) ───────────────────────────────────────── */
#toast, #toast_success, #toast_error, #toast_warning, #toast_info {{
    background: {t['bg3']};
    border: 1px solid {bds};
    border-left: 3px solid {a};
    border-radius: {RADIUS['md']}px;
}}
#toast_success {{ border-left-color: {t['success']}; }}
#toast_error {{ border-left-color: {t['error']}; }}
#toast_warning {{ border-left-color: {t['warning']}; }}
#toast_info {{ border-left-color: {t['info']}; }}
#toast_title {{ font-size: {FONT_BODY}px; font-weight: 700; color: {t['text0']}; }}
#toast_text {{ font-size: {FONT_CAPTION}px; color: {t['text2']}; }}

/* ── Fenêtre flottante ────────────────────────────────────────────── */
#float_win {{
    background: {t['bg1']};
    border: 1px solid {bds};
    border-radius: {RADIUS['xl']}px;
}}
#float_head {{
    background: {t['bg2']};
    border-top-left-radius: {RADIUS['xl']}px;
    border-top-right-radius: {RADIUS['xl']}px;
    border-bottom: 1px solid {bd};
}}
#float_row {{ background: transparent; border-radius: {RADIUS['md']}px; }}
#float_list {{ background: transparent; }}
#float_url {{
    background: {t['bg2']}; border: 1px solid {bd};
    border-radius: {RADIUS['md']}px; padding: 0 10px;
    font-size: {FONT_CAPTION}px; color: {t['text0']}; min-height: 30px;
}}
#float_url:focus {{ border: 1px solid {a}; }}
#float_url[invalid="true"] {{ border: 1px solid {t['error']}; }}
#float_url[valid="true"] {{ border: 1px solid {t['success']}; }}
#console {{
    background: {t['bg0']}; color: {t['text1']};
    border: 1px solid {bd}; border-radius: {RADIUS['md']}px;
    font-family: {MONO_STACK}; font-size: {FONT_CAPTION}px;
}}
#float_row:hover {{ background: {t['bg2']}; }}

/* ── Aide raccourcis ──────────────────────────────────────────────── */
#shortcut_overlay {{
    background: {t['bg2']};
    border: 1px solid {bds};
    border-radius: {RADIUS['xl']}px;
}}
#shortcut_key {{
    background: {t['bg4']}; color: {t['text0']};
    border: 1px solid {bd}; border-radius: {RADIUS['sm']}px;
    padding: 2px 8px;
    font-family: {MONO_STACK}; font-size: {FONT_CAPTION}px; font-weight: 700;
}}

/* ── Divers ───────────────────────────────────────────────────────── */
QSplitter::handle {{ background: {bd}; }}
QGroupBox {{
    border: 1px solid {bd}; border-radius: {RADIUS['lg']}px;
    margin-top: 14px; padding-top: 12px; font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 14px; padding: 0 6px;
    color: {t['text1']};
}}
QMessageBox {{ background: {t['bg1']}; }}
QMessageBox QLabel {{ color: {t['text1']}; }}
"""


# ═══════════════════════════════════════════════════════════════════════════
#  4. Icônes vectorielles (QPainter) — un seul jeu, recoloré, mis en cache
# ═══════════════════════════════════════════════════════════════════════════

_ICON_CACHE: dict = {}


def _paint_glyph(p: QPainter, name: str, s: float, color: QColor) -> None:
    """Trace un glyphe 24×24 (mis à l'échelle) au trait, style unique."""
    pen = QPen(color)
    pen.setWidthF(max(1.4, s / 14))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    k = s / 24.0
    p.scale(k, k)

    def line(x1, y1, x2, y2):
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    if name == "download":
        line(12, 3, 12, 15); line(7, 10, 12, 15); line(17, 10, 12, 15)
        p.drawPolyline([QPointF(4, 17), QPointF(4, 20), QPointF(20, 20), QPointF(20, 17)])
    elif name == "play":
        path = QPainterPath(QPointF(8, 5))
        path.lineTo(19, 12); path.lineTo(8, 19); path.closeSubpath()
        p.fillPath(path, color)
    elif name == "pause":
        line(9, 5, 9, 19); line(15, 5, 15, 19)
    elif name == "link":
        p.drawRoundedRect(QRectF(3, 9, 9, 6), 3, 3)
        p.drawRoundedRect(QRectF(12, 9, 9, 6), 3, 3)
        line(9, 12, 15, 12)
    elif name == "puzzle":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 3, 3)
        p.drawEllipse(QRectF(9.5, 2, 5, 5))
        p.drawEllipse(QRectF(9.5, 17, 5, 5))
    elif name == "clock":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        line(12, 7.5, 12, 12); line(12, 12, 15.5, 14)
    elif name == "gear":
        p.drawEllipse(QRectF(8, 8, 8, 8))
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        for i in range(8):
            ang = i * math.pi / 4
            cx, cy = 12 + 8.4 * math.cos(ang), 12 + 8.4 * math.sin(ang)
            line(12 + 6.6 * math.cos(ang), 12 + 6.6 * math.sin(ang), cx, cy)
    elif name == "folder":
        path = QPainterPath(QPointF(3, 7))
        path.lineTo(9, 7); path.lineTo(11, 9.5); path.lineTo(21, 9.5)
        path.lineTo(21, 19); path.lineTo(3, 19); path.closeSubpath()
        p.drawPath(path)
    elif name == "search":
        p.drawEllipse(QRectF(4, 4, 12, 12))
        line(16.5, 16.5, 20.5, 20.5)
    elif name == "filter":
        line(4, 6, 20, 6); line(7, 12, 17, 12); line(10, 18, 14, 18)
    elif name == "check":
        p.drawPolyline([QPointF(4, 12.5), QPointF(9.5, 18), QPointF(20, 6.5)])
    elif name == "alert":
        path = QPainterPath(QPointF(12, 4))
        path.lineTo(21, 19); path.lineTo(3, 19); path.closeSubpath()
        p.drawPath(path)
        line(12, 10, 12, 14); p.drawPoint(QPointF(12, 16.6))
    elif name == "x":
        line(6, 6, 18, 18); line(18, 6, 6, 18)
    elif name == "plus":
        line(12, 5, 12, 19); line(5, 12, 19, 12)
    elif name == "chevron-down":
        p.drawPolyline([QPointF(6, 9.5), QPointF(12, 15.5), QPointF(18, 9.5)])
    elif name == "chevron-left":
        p.drawPolyline([QPointF(14.5, 6), QPointF(8.5, 12), QPointF(14.5, 18)])
    elif name == "chevron-right":
        p.drawPolyline([QPointF(9.5, 6), QPointF(15.5, 12), QPointF(9.5, 18)])
    elif name == "film":
        p.drawRoundedRect(QRectF(3, 5, 18, 14), 2.5, 2.5)
        line(8, 5, 8, 19); line(16, 5, 16, 19)
        for y in (8.5, 12, 15.5):
            line(3, y, 8, y); line(16, y, 21, y)
    elif name == "music":
        p.drawEllipse(QRectF(5, 14, 5.5, 4.5))
        line(10.5, 16, 10.5, 5); line(10.5, 5, 18, 3.5); line(18, 3.5, 18, 13)
        p.drawEllipse(QRectF(12.5, 11.5, 5.5, 4.5))
    elif name == "list":
        for y in (7, 12, 17):
            p.drawPoint(QPointF(4.5, y)); line(8, y, 20, y)
    elif name == "refresh":
        p.drawArc(QRectF(4, 4, 16, 16), 40 * 16, 280 * 16)
        p.drawPolyline([QPointF(16.5, 3.5), QPointF(20, 6.5), QPointF(16, 8.5)])
    elif name == "trash":
        line(4, 7, 20, 7); line(9.5, 4.5, 14.5, 4.5)
        p.drawPolyline([QPointF(6, 7), QPointF(7, 20), QPointF(17, 20), QPointF(18, 7)])
        line(10.5, 11, 10.5, 16.5); line(13.5, 11, 13.5, 16.5)
    elif name == "copy":
        p.drawRoundedRect(QRectF(8, 8, 12, 12), 2.5, 2.5)
        p.drawPolyline([QPointF(16, 8), QPointF(16, 4), QPointF(4, 4), QPointF(4, 16), QPointF(8, 16)])
    elif name == "external":
        p.drawRoundedRect(QRectF(4, 8, 12, 12), 2.5, 2.5)
        line(13, 4, 20, 4); line(20, 4, 20, 11); line(20, 4, 12, 12)
    elif name == "window":
        p.drawRoundedRect(QRectF(3, 4, 18, 16), 2.5, 2.5)
        line(3, 9, 21, 9)
    elif name == "globe":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawEllipse(QRectF(8.5, 3, 7, 18))
        line(3.5, 12, 20.5, 12)
    elif name == "power":
        line(12, 4, 12, 12)
        p.drawArc(QRectF(5, 6, 14, 14), 300 * 16, 300 * 16)
    elif name == "inbox":
        p.drawPolyline([QPointF(3, 13), QPointF(7, 5), QPointF(17, 5),
                        QPointF(21, 13), QPointF(21, 19), QPointF(3, 19), QPointF(3, 13)])
        line(3, 13, 9, 13); line(15, 13, 21, 13)
    else:  # glyphe inconnu : point neutre (jamais d'exception)
        p.drawEllipse(QRectF(9, 9, 6, 6))


def icon(name: str, color: str = None, size: int = 20) -> QIcon:
    """Icône vectorielle monochrome, mise en cache par (nom, couleur, taille)."""
    color = color or T("text2")
    key = (name, color, size)
    hit = _ICON_CACHE.get(key)
    if hit is not None:
        return hit
    dpr = 2.0                                    # net sur écrans HiDPI
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    _paint_glyph(p, name, size * dpr, QColor(color))
    p.end()
    pix.setDevicePixelRatio(dpr)
    ico = QIcon(pix)
    _ICON_CACHE[key] = ico
    return ico


def app_icon(size: int = 64) -> QIcon:
    """Icône applicative (barre des tâches / tray) : pastille accent + glyphe."""
    key = ("__app__", T("accent"), size)
    hit = _ICON_CACHE.get(key)
    if hit is not None:
        return hit
    dpr = 2.0
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor(T("accent")))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size * dpr, size * dpr), size * dpr * 0.28,
                      size * dpr * 0.28)
    p.translate(size * dpr * 0.18, size * dpr * 0.18)
    _paint_glyph(p, "download", size * dpr * 0.64, QColor("#FFFFFF"))
    p.end()
    pix.setDevicePixelRatio(dpr)
    ico = QIcon(pix)
    _ICON_CACHE[key] = ico
    return ico


def clear_icon_cache() -> None:
    """Après un changement de thème : les couleurs des glyphes changent."""
    _ICON_CACHE.clear()
