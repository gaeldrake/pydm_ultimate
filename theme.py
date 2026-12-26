"""PyDM Ultimate — design system (unique source de vérité visuelle).

Ce module ne contient **que** des valeurs de design et leur traduction en Qt :

1. **Palette** — une palette de référence (``midnight``) conforme à la
   spécification, plus deux déclinaisons structurées à l'identique (``ocean``,
   ``light``). Aucune couleur n'est écrite dans un écran : tout passe par
   ``T("role")``.
2. **Tokens** — typographie (Inter via ``QFontDatabase``, repli Segoe UI),
   grille d'espacement 4/8/12/16/24/32/48, rayons 8/12/16, hauteurs de contrôle
   40, lignes de tableau 44, icônes 16/20, durées 150-200 ms, mise en page
   (marge 24, largeur max 1200, barre latérale 240/64, barre du haut 64).
3. **Feuille de style** — ``build_stylesheet()`` produit l'unique QSS ;
   ``write_stylesheet()`` l'écrit dans ``style.qss`` (généré, jamais édité à la
   main). Tous les états y sont : normal, survol, pressé, focus, désactivé,
   coché, sélectionné, vide.
4. **Icônes** — une seule famille, **Lucide** : SVG officiels (24×24, trait 2 px,
   bouts arrondis) rendus par ``QSvgRenderer`` et teintés par le thème.
5. **Effets** — ombres portées ``QGraphicsDropShadowEffect`` (flou 24, décalage
   8, usage sobre) et transitions ``QPropertyAnimation`` de 150 à 200 ms.

Générer la feuille ::

    python theme.py            # écrit style.qss à côté de ce fichier

Le module ``themes`` reste un simple ré-export pour la compatibilité.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QWidget

try:                                                   # QtSvg est optionnel
    from PySide6.QtSvg import QSvgRenderer
except Exception:                                      # pragma: no cover
    QSvgRenderer = None


# ═══════════════════════════════════════════════════════════════════════════
#  1. Palettes
# ═══════════════════════════════════════════════════════════════════════════

DEFAULT_THEME = "midnight"

PALETTES = {
    # ── Palette de référence (spécification appliquée à la lettre) ──────
    "midnight": {
        "name": "Midnight", "dark": True,
        "bg0": "#0B0D12",          # fond de fenêtre
        "bg1": "#12151C",          # surface / page
        "bg2": "#181C25",          # carte, panneau
        "bg3": "#12151C",          # champ (plus sombre que la carte)
        "bg4": "#202531",          # survol
        "bg5": "#2A3040",          # pressé / actif (dérivé du survol)
        "border": "#262C38",
        "border_strong": "#303A4C",
        "accent": "#6C5CE7",
        "accent2": "#7D6FF0",      # accent survolé
        "accent3": "#5A4BD1",      # accent pressé
        "accent_text": "#FFFFFF",
        "success": "#22C55E",
        "warning": "#F59E0B",
        "error": "#EF4444",
        "info": "#A79BF5",         # dérivé : lisible sur les cartes
        "text0": "#F2F4F8",        # texte principal, titres
        "text1": "#D6DBE5",        # corps
        "text2": "#9AA3B2",        # secondaire, métadonnées
        "text3": "#5A6272",        # désactivé
        "video": "#A79BF5", "audio": "#7DD3FC", "playlist": "#C4B5FD",
    },
    # ── Déclinaison froide : mêmes rôles, surfaces bleutées ────────────
    "ocean": {
        "name": "Ocean", "dark": True,
        "bg0": "#070C15", "bg1": "#0C141F", "bg2": "#131D2B",
        "bg3": "#0C141F", "bg4": "#1B2939", "bg5": "#243447",
        "border": "#22303F", "border_strong": "#2E4155",
        "accent": "#6C5CE7", "accent2": "#7D6FF0", "accent3": "#5A4BD1",
        "accent_text": "#FFFFFF",
        "success": "#22C55E", "warning": "#F59E0B", "error": "#F87171",
        "info": "#A79BF5",
        "text0": "#F2F4F8", "text1": "#D3DCE8", "text2": "#93A3B8",
        "text3": "#5A6272",
        "video": "#A79BF5", "audio": "#7DD3FC", "playlist": "#C4B5FD",
    },
    # ── Déclinaison claire : mêmes rôles, inversés ─────────────────────
    "light": {
        "name": "Light", "dark": False,
        "bg0": "#EEF1F6", "bg1": "#F7F9FC", "bg2": "#FFFFFF",
        "bg3": "#FFFFFF", "bg4": "#EDF0F6", "bg5": "#E2E7EF",
        "border": "#DCE1EA", "border_strong": "#C3CAD6",
        "accent": "#6C5CE7", "accent2": "#7D6FF0", "accent3": "#5A4BD1",
        "accent_text": "#FFFFFF",
        "success": "#15803D", "warning": "#B45309", "error": "#DC2626",
        "info": "#4C3FD0",
        "text0": "#0B0D12", "text1": "#2A3140", "text2": "#5C6675",
        "text3": "#8A93A3",
        "video": "#4C3FD0", "audio": "#0369A1", "playlist": "#6D28D9",
    },
}

THEMES = PALETTES                     # alias historique
CURRENT_THEME = DEFAULT_THEME


def theme(key: str = None) -> dict:
    """Palette résolue (retombe sur la palette de référence)."""
    return PALETTES.get(key or CURRENT_THEME, PALETTES[DEFAULT_THEME])


def theme_display_name(key: str = None) -> str:
    return theme(key).get("name", DEFAULT_THEME)


def T(role: str, key: str = None) -> str:
    """Couleur d'un rôle : ``T("text2")``, ``T("accent", "ocean")``."""
    pal = theme(key)
    return pal.get(role, pal["text1"])


def alpha(color: str, a: float) -> str:
    """``#RRGGBB`` + opacité → ``rgba(...)`` (jamais ``#RRGGBBAA`` en QSS)."""
    c = (color or "").lstrip("#")
    if len(c) != 6:
        return color
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except ValueError:
        return color
    return f"rgba({r},{g},{b},{max(0.0, min(1.0, a))})"


def mix(c1: str, c2: str, ratio: float = 0.5) -> str:
    """Mélange linéaire de deux couleurs (ratio = part de ``c1``)."""
    def rgb(c):
        c = (c or "").lstrip("#")
        return [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    try:
        a, b = rgb(c1), rgb(c2)
    except (ValueError, IndexError):
        return c1
    r = max(0.0, min(1.0, ratio))
    return "#" + "".join(f"{round(a[i] * r + b[i] * (1 - r)):02X}" for i in range(3))


# ═══════════════════════════════════════════════════════════════════════════
#  2. Tokens
# ═══════════════════════════════════════════════════════════════════════════

# Typographie — Inter chargée depuis assets/fonts, repli Segoe UI.
FONT_STACK = "'Inter', 'Segoe UI Variable Text', 'Segoe UI', 'SF Pro Text', system-ui, sans-serif"
MONO_STACK = "'JetBrains Mono', 'Cascadia Mono', 'SF Mono', 'DejaVu Sans Mono', monospace"
FONT_FILES_DIRS = ("assets/fonts", "fonts", "assets")

FONT_DISPLAY = 24      # titre de page — 700
FONT_H1      = 18      # titre de section — 600
FONT_TITLE   = 15      # titre de carte — 600
FONT_BODY    = 14      # texte courant — 400
FONT_CAPTION = 12      # légende — 500
FONT_KPI     = 28      # chiffre clé — 700
FONT_MICRO   = 11      # badges (dérivé de caption)

WEIGHT_BODY   = 400
WEIGHT_MEDIUM = 500
WEIGHT_TITLE  = 600
WEIGHT_BOLD   = 700

# Grille d'espacement (4 et 8)
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "2xl": 32, "3xl": 48}

# Rayons : champs/boutons 8, cartes 12, modales 16
RADIUS = {"sm": 8, "md": 12, "lg": 16, "xl": 20, "pill": 999}

# Hauteurs et tailles
HEIGHT = {
    "control": 40, "button": 40, "field": 40, "nav": 40,
    "row": 44, "topbar": 64, "header": 64,
    "compact": 28, "icon_sm": 16, "icon": 20, "icon_lg": 24,
    "icon_xl": 32,                  # état vide : seule icône > 24 px
}
BORDER = 1
FOCUS = 2

# Mise en page
LAYOUT = {
    "page": SPACE["xl"],            # marge de page 24
    "max_width": 1200,              # colonne de contenu centrée
    "gap": SPACE["lg"],             # entre cartes 16
    "field_gap": SPACE["md"],       # entre champs 12
    "label_gap": 6,                 # label ↔ champ
    "card_pad": 20,
    "card_pad_sm": SPACE["lg"],     # 16
    "sidebar": 240,
    "sidebar_collapsed": 64,
    "topbar": HEIGHT["topbar"],
    "window_w": 1280, "window_h": 800,
    "min_w": 960, "min_h": 640,
    "grid_cols": 4, "grid_cols_narrow": 2,
    "header_wrap": 820,          # sous 820 px : actions d'en-tête sur 2 lignes
    "columns_breakpoint": 980,   # sous 980 px : colonnes empilées
    "grid_breakpoint": 620,      # sous 620 px de contenu : 2 colonnes
    "grid_breakpoint_1": 380,    # sous 380 px : 1 colonne
    "float_w": 320,                 # mini-fenêtre de suivi
}

# Durées de transition (ms)
DURATION = {"fast": 150, "base": 180, "slow": 200}

# Ombres : flou 24, décalage 8
SHADOW = {"blur": 24, "dy": 8, "alpha": 0.35}


# ═══════════════════════════════════════════════════════════════════════════
#  3. Polices
# ═══════════════════════════════════════════════════════════════════════════

_FONTS_LOADED = False
FONT_FAMILY = "Inter"


def load_fonts() -> str:
    """Charge Inter depuis ``assets/fonts`` (QFontDatabase), sinon repli.

    Renvoie la famille réellement utilisée. Idempotent : à appeler une fois au
    démarrage, avant de construire la première fenêtre.
    """
    global _FONTS_LOADED, FONT_FAMILY
    if _FONTS_LOADED:
        return FONT_FAMILY
    _FONTS_LOADED = True

    loaded = []
    root = Path(__file__).resolve().parent
    extensions = (".ttf", ".otf", ".ttc", ".woff", ".woff2")
    for rel in FONT_FILES_DIRS:
        folder = root / rel
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in extensions:
                continue
            # Inter uniquement : on ne veut pas embarquer n'importe quelle police.
            if "inter" not in path.name.lower():
                continue
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                loaded.extend(QFontDatabase.applicationFontFamilies(font_id))

    families = set(QFontDatabase.families())
    for candidate in ("Inter", "Inter Variable", "Inter Display"):
        if candidate in loaded or candidate in families:
            FONT_FAMILY = candidate
            break
    else:
        FONT_FAMILY = "Segoe UI" if "Segoe UI" in families else "Sans Serif"
    return FONT_FAMILY


def app_font(size: int = FONT_BODY, weight: int = WEIGHT_BODY) -> QFont:
    """QFont prêt à l'emploi (famille chargée ou repli système)."""
    load_fonts()
    font = QFont(FONT_FAMILY)
    font.setPixelSize(size)
    font.setWeight(QFont.Weight(weight))
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


# ═══════════════════════════════════════════════════════════════════════════
#  4. Assets SVG des sous-contrôles QSS
# ═══════════════════════════════════════════════════════════════════════════

# QSS ne sait dessiner ni triangle ni coche : on écrit de petits SVG générés
# dans un dossier temporaire (jamais dans le dépôt), un fichier par couleur.

_ASSET_DIR = Path(tempfile.gettempdir()) / "pydm-ui-assets"

_SVG_CHECK = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
              'stroke="{c}" stroke-width="3" stroke-linecap="round" '
              'stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>')
_SVG_CHEVRON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                'stroke="{c}" stroke-width="2.4" stroke-linecap="round" '
                'stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>')
_SVG_CARET = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
              'stroke="{c}" stroke-width="3" stroke-linecap="round" '
              'stroke-linejoin="round"><path d="m6 15 6-6 6 6"/></svg>')
_SVG_DOT = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{c}">'
            '<circle cx="12" cy="12" r="5"/></svg>')


def _asset(svg: str, color: str, tag: str) -> str:
    name = f"{tag}_{color.lstrip('#').lower()}.svg"
    path = _ASSET_DIR / name
    try:
        _ASSET_DIR.mkdir(parents=True, exist_ok=True)
        wanted = svg.format(c=color)
        if not path.exists() or path.read_text(encoding="utf-8") != wanted:
            path.write_text(wanted, encoding="utf-8")
    except OSError:                                    # pragma: no cover
        return "none"
    return f"url({path.as_posix()})"


# ═══════════════════════════════════════════════════════════════════════════
#  5. Feuille de style unique
# ═══════════════════════════════════════════════════════════════════════════

def build_stylesheet(theme_key: str = None) -> str:
    """QSS complet pour une palette. Aucun style ne vit dans les écrans."""
    t = theme(theme_key)
    a = t["accent"]
    a2, a3 = t["accent2"], t["accent3"]
    bd, bds = t["border"], t["border_strong"]
    ring = a
    soft = alpha(a, 0.16)
    soft2 = alpha(a, 0.24)
    chev = _asset(_SVG_CHEVRON, t["text2"], "chevron")
    caret = _asset(_SVG_CARET, t["text2"], "caret")
    check = _asset(_SVG_CHECK, t["accent_text"], "check")
    dot = _asset(_SVG_DOT, t["accent_text"], "dot")

    return f"""
/* ═══ PyDM Ultimate — feuille générée par theme.py (ne pas éditer) ═══ */

/* ── Base ─────────────────────────────────────────────────────────── */
* {{ outline: 0; }}
QWidget {{
    background-color: {t['bg1']};
    color: {t['text1']};
    font-family: {FONT_STACK};
    font-size: {FONT_BODY}px;
    font-weight: {WEIGHT_BODY};
    selection-background-color: {a};
    selection-color: {t['accent_text']};
}}
QMainWindow, QDialog {{ background-color: {t['bg0']}; }}
QLabel, QCheckBox, QRadioButton, QGroupBox {{ background: transparent; }}
QToolTip {{
    background-color: {t['bg2']}; color: {t['text0']};
    border: {BORDER}px solid {bds}; border-radius: {RADIUS['sm']}px;
    padding: {SPACE['sm']}px {SPACE['md']}px;
    font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_MEDIUM};
}}
QStatusBar {{
    background: {t['bg0']}; color: {t['text2']};
    border-top: {BORDER}px solid {bd};
    font-size: {FONT_CAPTION}px;
}}
QStatusBar::item {{ border: none; }}

/* ── Surfaces ─────────────────────────────────────────────────────── */
#page {{ background: {t['bg1']}; }}
#content {{ background: transparent; }}
#topbar {{
    background: {t['bg0']};
    border-bottom: {BORDER}px solid {bd};
    min-height: {LAYOUT['topbar']}px;
    max-height: {LAYOUT['topbar']}px;
}}
/* La barre d'actions n'a pas de hauteur imposée : elle se replie sur deux
   lignes à la largeur minimale de la fenêtre. */
#toolbar {{
    background: {t['bg0']};
    border-bottom: {BORDER}px solid {bd};
}}
#topbar QLabel {{ background: transparent; }}
#panel, #card, #hero {{
    background: {t['bg2']};
    border: {BORDER}px solid {bd};
    border-radius: {RADIUS['md']}px;
}}
#card:hover, #card_hover:hover {{ background: {mix(t['bg4'], t['bg2'], 0.5)}; }}
#card_pad {{ background: transparent; }}
#download_card {{
    background: {t['bg2']};
    border: {BORDER}px solid {bd};
    border-radius: {RADIUS['md']}px;
}}
#download_card:hover {{ border-color: {bds}; background: {mix(t['bg4'], t['bg2'], 0.45)}; }}
#sep {{ background: {bd}; border: none; max-height: 1px; min-height: 1px; }}
#sidebar {{
    background: {t['bg0']};
    border-right: {BORDER}px solid {bd};
}}

/* ── Typographie ──────────────────────────────────────────────────── */
#page_title {{
    font-size: {FONT_DISPLAY}px; font-weight: {WEIGHT_BOLD}; color: {t['text0']};
    letter-spacing: -0.4px;
}}
#page_subtitle {{ font-size: {FONT_BODY}px; font-weight: {WEIGHT_BODY}; color: {t['text2']}; }}
#section_label {{
    font-size: {FONT_H1}px; font-weight: {WEIGHT_TITLE}; color: {t['text0']};
    letter-spacing: -0.2px;
}}
#section_caption {{
    font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_MEDIUM}; color: {t['text3']};
    letter-spacing: 1.1px;
}}
#label_title {{ font-size: {FONT_TITLE}px; font-weight: {WEIGHT_TITLE}; color: {t['text0']}; }}
#label_body {{ font-size: {FONT_BODY}px; font-weight: {WEIGHT_BODY}; color: {t['text1']}; }}
#label_meta {{ font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_MEDIUM}; color: {t['text2']}; }}
#label_mono {{
    font-family: {MONO_STACK}; font-size: {FONT_CAPTION}px;
    font-weight: {WEIGHT_TITLE}; color: {t['text2']};
}}
#kpi_value {{ font-size: {FONT_KPI}px; font-weight: {WEIGHT_BOLD}; color: {t['text0']}; }}
#kpi_label {{
    font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_MEDIUM}; color: {t['text2']};
}}
#kpi_hint {{ font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_BODY}; color: {t['text3']}; }}
#kpi_value[role="success"] {{ color: {t['success']}; }}
#kpi_value[role="error"] {{ color: {t['error']}; }}
#kpi_value[role="warning"] {{ color: {t['warning']}; }}
#kpi_value[role="info"] {{ color: {t['info']}; }}
#kpi_value[role="accent"] {{ color: {t['accent2']}; }}
#logo_badge {{
    background: {a}; color: {t['accent_text']};
    border-radius: {RADIUS['sm']}px;
}}
#logo_title {{
    font-size: {FONT_H1}px; font-weight: {WEIGHT_BOLD}; color: {t['text0']};
    letter-spacing: -0.3px;
}}
#logo_sub {{
    font-size: {FONT_MICRO}px; font-weight: {WEIGHT_TITLE}; color: {a2};
    letter-spacing: 1.4px;
}}
#hint {{ color: {t['text3']}; font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_BODY}; }}
#empty_hint {{
    background: {t['bg2']}; border: {BORDER}px dashed {bds};
    border-radius: {RADIUS['md']}px; color: {t['text2']};
    font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_BODY};
}}
#toast_layer {{ background: transparent; }}

/* ── Champs ───────────────────────────────────────────────────────── */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {t['bg3']};
    border: {BORDER}px solid {bd};
    border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['lg'] - BORDER}px;
    min-height: {HEIGHT['field']}px;
    color: {t['text0']};
    font-size: {FONT_BODY}px;
}}
QPlainTextEdit, QTextEdit {{ padding: {SPACE['sm']}px {SPACE['md']}px; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
    border-color: {bds}; background: {mix(t['bg4'], t['bg3'], 0.5)};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: {FOCUS}px solid {ring};
    padding: 0 {SPACE['lg'] - FOCUS}px;
    background: {t['bg2']};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QPlainTextEdit:disabled, QTextEdit:disabled {{
    color: {t['text3']}; background: {t['bg1']}; border-color: {bd};
}}
QLineEdit[invalid="true"] {{ border: {FOCUS}px solid {t['error']}; }}
QLineEdit[valid="true"] {{ border: {FOCUS}px solid {t['success']}; }}
QComboBox {{ padding-right: 34px; }}
QComboBox::drop-down {{
    border: none; width: 28px; subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{ image: {chev}; width: 12px; height: 12px; }}
QComboBox::down-arrow:disabled {{ image: none; }}
QComboBox:on {{ border-color: {a}; }}
QComboBox QAbstractItemView {{
    background: {t['bg2']}; color: {t['text1']};
    border: {BORDER}px solid {bds}; border-radius: {RADIUS['sm']}px;
    padding: {SPACE['xs']}px; outline: 0;
    selection-background-color: {soft}; selection-color: {t['text0']};
}}
QComboBox QAbstractItemView::item {{
    min-height: {HEIGHT['control'] - SPACE['md']}px; padding: 0 {SPACE['sm']}px;
    border-radius: {RADIUS['sm'] - 2}px;
}}
QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right;
    width: 20px; height: 50%; border: none; margin: 2px 3px 0 0;
    background: transparent; border-top-right-radius: {RADIUS['sm'] - 2}px;
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right;
    width: 20px; height: 50%; border: none; margin: 0 3px 2px 0;
    background: transparent; border-bottom-right-radius: {RADIUS['sm'] - 2}px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{
    background: {t['bg4']};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: {caret}; width: 8px; height: 8px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: {chev}; width: 8px; height: 8px; }}

/* ── Cases, boutons radio, interrupteurs ──────────────────────────── */
QCheckBox, QRadioButton {{
    spacing: {SPACE['md']}px; color: {t['text1']};
    min-height: {HEIGHT['control']}px; font-size: {FONT_BODY}px;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 18px; height: 18px;
    border: {BORDER}px solid {bds}; background: {t['bg3']};
    border-radius: 5px;
}}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {a}; }}
QCheckBox::indicator:checked {{
    background: {a}; border-color: {a}; image: {check};
}}
QRadioButton::indicator:checked {{ background: {a}; border-color: {a}; image: {dot}; }}
QCheckBox::indicator:checked:hover, QRadioButton::indicator:checked:hover {{
    background: {a2}; border-color: {a2};
}}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
    border: {FOCUS}px solid {ring};
}}
QCheckBox:disabled, QRadioButton:disabled {{ color: {t['text3']}; }}
QCheckBox::indicator:disabled {{ background: {t['bg1']}; border-color: {bd}; }}
QCheckBox::indicator:checked:disabled {{
    background: {t['bg5']}; border-color: {bd}; image: none;
}}
/* Interrupteur : widget dessiné (ui/components/controls.py), état via QSS */
#switch_track {{ background: {t['bg5']}; border-radius: 11px; border: none; }}
#switch_track[on="true"] {{ background: {a}; }}
#switch_knob {{ background: {t['text0']}; border-radius: 8px; border: none; }}

/* ── Boutons ──────────────────────────────────────────────────────── */
QPushButton {{
    background: {t['bg2']}; color: {t['text1']};
    border: {BORDER}px solid {bd}; border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['lg']}px; min-height: {HEIGHT['button']}px;
    font-size: {FONT_BODY}px; font-weight: {WEIGHT_TITLE};
}}
QPushButton:hover {{ background: {t['bg4']}; color: {t['text0']}; border-color: {bds}; }}
QPushButton:pressed {{ background: {t['bg5']}; }}
QPushButton:focus {{ border: {FOCUS}px solid {ring}; padding: 0 {SPACE['lg'] - BORDER}px; }}
QPushButton:disabled {{
    background: {t['bg1']}; color: {t['text3']}; border-color: {bd};
}}
#btn_primary {{
    background: {a}; color: {t['accent_text']};
    border: {BORDER}px solid {a}; border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['lg']}px; min-height: {HEIGHT['button']}px;
    font-size: {FONT_BODY}px; font-weight: {WEIGHT_TITLE};
}}
/* Survol : bordure et halo dans l'accent clair, fond conservé → texte blanc
   à 4.86:1 (blanc sur #7D6FF0 ne plafonne qu'à 3.9:1). */
#btn_primary:hover {{
    background: {mix(a, a2, 0.7)}; border-color: {a2}; color: {t['accent_text']};
}}
#btn_primary:pressed {{ background: {a3}; border-color: {a3}; }}
#btn_primary:focus {{ border: {FOCUS}px solid {t['text0']}; padding: 0 {SPACE['lg'] - BORDER}px; }}
#btn_primary:disabled {{
    background: {t['bg5']}; color: {t['text3']}; border-color: {bd};
}}
#btn_secondary {{
    background: transparent; color: {t['text1']};
    border: {BORDER}px solid {bd}; border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['lg']}px; min-height: {HEIGHT['button']}px;
    font-weight: {WEIGHT_MEDIUM};
}}
#btn_secondary:hover {{ background: {t['bg4']}; color: {t['text0']}; border-color: {a2}; }}
#btn_secondary:pressed {{ background: {t['bg5']}; }}
#btn_secondary:focus {{ border: {FOCUS}px solid {ring}; padding: 0 {SPACE['lg'] - BORDER}px; }}
#btn_secondary:disabled {{ color: {t['text3']}; border-color: {bd}; background: transparent; }}
#btn_ghost {{
    background: transparent; color: {t['text2']}; border: {BORDER}px solid transparent;
    border-radius: {RADIUS['sm']}px; padding: 0 {SPACE['md']}px;
    min-height: {HEIGHT['button']}px; font-weight: {WEIGHT_MEDIUM};
}}
#btn_ghost:hover {{ background: {t['bg4']}; color: {t['text0']}; }}
#btn_ghost:pressed {{ background: {t['bg5']}; }}
#btn_ghost:focus {{ border: {FOCUS}px solid {ring}; }}
#btn_ghost:disabled {{ color: {t['text3']}; background: transparent; }}
#btn_danger {{
    background: transparent; color: {t['error']};
    border: {BORDER}px solid {alpha(t['error'], 0.45)};
    border-radius: {RADIUS['sm']}px; padding: 0 {SPACE['lg']}px;
    min-height: {HEIGHT['button']}px; font-weight: {WEIGHT_TITLE};
}}
#btn_danger:hover {{ background: {alpha(t['error'], 0.12)}; border-color: {t['error']}; }}
#btn_danger:pressed {{ background: {alpha(t['error'], 0.2)}; }}
#btn_danger:focus {{ border: {FOCUS}px solid {t['error']}; padding: 0 {SPACE['lg'] - BORDER}px; }}
#btn_danger:disabled {{ color: {t['text3']}; border-color: {bd}; background: transparent; }}
#btn_success {{
    background: {t['success']}; color: {t['bg0']};
    border: {BORDER}px solid {t['success']}; border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['lg']}px; min-height: {HEIGHT['button']}px;
    font-weight: {WEIGHT_TITLE};
}}
#btn_success:hover {{ background: {mix(t['success'], t['bg0'], 0.88)}; }}
#btn_success:focus {{ border: {FOCUS}px solid {t['text0']}; }}
#btn_success:disabled {{ background: {t['bg5']}; color: {t['text3']}; border-color: {bd}; }}
#btn_icon {{
    background: transparent; color: {t['text2']}; border: {BORDER}px solid transparent;
    border-radius: {RADIUS['sm']}px; padding: 0;
    min-height: {HEIGHT['control']}px; min-width: {HEIGHT['control']}px;
}}
#btn_icon:hover {{ background: {t['bg4']}; color: {t['text0']}; }}
#btn_icon:pressed {{ background: {t['bg5']}; }}
#btn_icon:focus {{ border: {FOCUS}px solid {ring}; }}
#btn_icon:disabled {{ color: {t['text3']}; background: transparent; }}
#btn_card {{
    background: {t['bg4']}; color: {t['text1']}; border: none;
    border-radius: {RADIUS['sm'] - 2}px; padding: 0 {SPACE['md']}px;
    min-height: {HEIGHT['compact']}px; font-size: {FONT_CAPTION}px;
    font-weight: {WEIGHT_MEDIUM};
}}
#btn_card:hover {{ background: {t['bg5']}; color: {t['text0']}; }}
#btn_card:focus {{ border: {FOCUS}px solid {ring}; }}
#btn_card:disabled {{ color: {t['text3']}; background: {t['bg2']}; }}
#btn_card_danger {{
    background: transparent; color: {t['error']}; border: none;
    border-radius: {RADIUS['sm'] - 2}px; padding: 0 {SPACE['md']}px;
    min-height: {HEIGHT['compact']}px; font-size: {FONT_CAPTION}px;
    font-weight: {WEIGHT_MEDIUM};
}}
#btn_card_danger:hover {{ background: {alpha(t['error'], 0.12)}; }}
#btn_card_danger:focus {{ border: {FOCUS}px solid {t['error']}; }}

/* ── Barre latérale ───────────────────────────────────────────────── */
#nav_item {{
    background: transparent; color: {t['text2']};
    border: {BORDER}px solid transparent; border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['md']}px; min-height: {HEIGHT['nav']}px;
    text-align: left; font-weight: {WEIGHT_MEDIUM}; font-size: {FONT_BODY}px;
}}
#nav_item:hover {{ background: {t['bg2']}; color: {t['text0']}; }}
#nav_item:focus {{ border-color: {a}; }}
#nav_item_active {{
    background: {soft}; color: {t['text0']};
    border: {BORDER}px solid {soft2}; border-radius: {RADIUS['sm']}px;
    padding: 0 {SPACE['md']}px; min-height: {HEIGHT['nav']}px;
    text-align: left; font-weight: {WEIGHT_TITLE}; font-size: {FONT_BODY}px;
}}
#nav_item_active:focus {{ border-color: {a2}; }}
#nav_count {{
    background: {t['bg4']}; color: {t['text1']};
    border-radius: {RADIUS['sm']}px; padding: 0 {SPACE['xs'] + 2}px;
    font-size: {FONT_MICRO}px; font-weight: {WEIGHT_BOLD}; min-width: 18px;
}}
#service_dot_on {{ color: {t['success']}; font-size: {FONT_CAPTION}px; }}
#service_dot_off {{ color: {t['text3']}; font-size: {FONT_CAPTION}px; }}
#service_dot_warn {{ color: {t['warning']}; font-size: {FONT_CAPTION}px; }}

/* ── Onglets ──────────────────────────────────────────────────────── */
QTabWidget::pane {{ border: none; background: transparent; top: -1px; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {t['text2']};
    padding: 0 {SPACE['lg']}px; margin-right: {SPACE['sm']}px;
    border: {BORDER}px solid transparent; border-radius: {RADIUS['sm']}px;
    min-height: {HEIGHT['control']}px;
    font-weight: {WEIGHT_TITLE}; font-size: {FONT_BODY}px;
}}
QTabBar::tab:hover {{ background: {t['bg2']}; color: {t['text0']}; }}
QTabBar::tab:selected {{ background: {soft}; color: {t['text0']}; border-color: {soft2}; }}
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
#progress_thin {{ height: 4px; border-radius: 2px; background: {t['bg4']}; }}
#progress_hero {{ height: 8px; border-radius: 4px; }}
#progress_hero::chunk {{ border-radius: 4px; }}

/* ── Tableaux ─────────────────────────────────────────────────────── */
QTableWidget, QTableView {{
    background: transparent; alternate-background-color: transparent;
    border: none; gridline-color: transparent;
    selection-background-color: {soft}; selection-color: {t['text0']};
    font-size: {FONT_BODY}px;
}}
QHeaderView::section {{
    background: transparent; color: {t['text2']};
    border: none; border-bottom: {BORDER}px solid {bd};
    padding: {SPACE['sm']}px {SPACE['md']}px;
    font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_TITLE};
}}
QHeaderView::section:hover {{ color: {t['text0']}; }}
QTableWidget::item {{
    padding: 0 {SPACE['md']}px; border: none;
    border-bottom: {BORDER}px solid {alpha(t['border'], 0.6)};
}}
QTableWidget::item:hover {{ background: {t['bg4']}; }}
QTableWidget::item:selected {{ background: {soft}; color: {t['text0']}; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QListWidget {{
    background: {t['bg2']}; border: {BORDER}px solid {bd};
    border-radius: {RADIUS['md']}px; padding: {SPACE['xs']}px; color: {t['text1']};
}}
QListWidget::item {{ padding: {SPACE['sm']}px {SPACE['md']}px; border-radius: {RADIUS['sm'] - 2}px; }}
QListWidget::item:hover {{ background: {t['bg4']}; }}
QListWidget::item:selected {{ background: {soft}; color: {t['text0']}; }}

/* ── Barres de défilement fines ───────────────────────────────────── */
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
QScrollArea {{ background: transparent; border: none; }}

/* ── Menus ────────────────────────────────────────────────────────── */
QMenu {{
    background: {t['bg2']}; border: {BORDER}px solid {bds};
    border-radius: {RADIUS['sm']}px; padding: {SPACE['xs']}px;
}}
QMenu::item {{
    padding: {SPACE['sm']}px {SPACE['lg']}px;
    border-radius: {RADIUS['sm'] - 2}px; color: {t['text1']};
    min-height: {HEIGHT['control'] - SPACE['md']}px;
}}
QMenu::item:selected {{ background: {soft}; color: {t['text0']}; }}
QMenu::item:disabled {{ color: {t['text3']}; }}
QMenu::separator {{ height: 1px; background: {bd}; margin: {SPACE['xs']}px {SPACE['sm']}px; }}

/* ── Pastilles d'état ─────────────────────────────────────────────── */
#pill_success, #pill_warning, #pill_error, #pill_info, #pill_idle, #pill_playlist {{
    border-radius: {RADIUS['sm']}px; padding: 2px {SPACE['sm']}px;
    font-size: {FONT_MICRO}px; font-weight: {WEIGHT_BOLD};
    border: {BORDER}px solid transparent;
}}
#pill_success {{ background: {alpha(t['success'], 0.14)}; color: {t['success']};
                  border-color: {alpha(t['success'], 0.35)}; }}
#pill_warning {{ background: {alpha(t['warning'], 0.14)}; color: {t['warning']};
                  border-color: {alpha(t['warning'], 0.35)}; }}
#pill_error {{ background: {alpha(t['error'], 0.14)}; color: {t['error']};
                border-color: {alpha(t['error'], 0.35)}; }}
#pill_info {{ background: {alpha(t['info'], 0.14)}; color: {t['info']};
               border-color: {alpha(t['info'], 0.35)}; }}
#pill_idle {{ background: {t['bg4']}; color: {t['text2']}; border-color: {bd}; }}
#pill_playlist {{ background: {alpha(t['playlist'], 0.14)}; color: {t['playlist']};
                   border-color: {alpha(t['playlist'], 0.35)}; }}
#chip {{
    background: {t['bg4']}; color: {t['text1']};
    border-radius: {RADIUS['sm']}px; padding: 2px {SPACE['sm']}px;
    font-size: {FONT_MICRO}px; font-weight: {WEIGHT_MEDIUM};
}}
#msg_error {{ color: {t['error']}; font-size: {FONT_CAPTION}px; }}
#msg_warning {{ color: {t['warning']}; font-size: {FONT_CAPTION}px; }}
#msg_info {{ color: {t['info']}; font-size: {FONT_CAPTION}px; }}
#msg_success {{ color: {t['success']}; font-size: {FONT_CAPTION}px; }}

/* ── Zone d'URL et glisser-déposer ────────────────────────────────── */
#url_bar {{
    background: {t['bg3']}; border: {BORDER}px solid {bd};
    border-radius: {RADIUS['sm']}px; padding: 0 {SPACE['lg']}px;
    min-height: {HEIGHT['field'] + 8}px; color: {t['text0']};
    font-size: {FONT_TITLE}px; font-weight: {WEIGHT_BODY};
}}
#url_bar:hover {{ border-color: {bds}; }}
#url_bar:focus {{ border: {FOCUS}px solid {ring}; padding: 0 {SPACE['lg'] - FOCUS}px; }}
#drop_zone {{
    background: transparent; border: {BORDER}px dashed {bds};
    border-radius: {RADIUS['md']}px; color: {t['text2']};
    min-height: {HEIGHT['control'] + SPACE['xs']}px;
    font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_MEDIUM};
}}
#drop_zone_active {{
    background: {soft}; border: {BORDER}px dashed {a2}; color: {t['text0']};
    border-radius: {RADIUS['md']}px;
}}
#empty_state {{
    background: {t['bg2']}; border: {BORDER}px solid {bd};
    border-radius: {RADIUS['md']}px;
}}
#empty_title {{ font-size: {FONT_H1}px; font-weight: {WEIGHT_TITLE}; color: {t['text0']}; }}
#empty_text {{ font-size: {FONT_BODY}px; font-weight: {WEIGHT_BODY}; color: {t['text2']}; }}

/* ── Notifications ────────────────────────────────────────────────── */
#toast, #toast_success, #toast_error, #toast_warning, #toast_info {{
    background: {t['bg2']};
    border: {BORDER}px solid {bds};
    border-left: 3px solid {a};
    border-radius: {RADIUS['md']}px;
}}
#toast_success {{ border-left-color: {t['success']}; }}
#toast_error {{ border-left-color: {t['error']}; }}
#toast_warning {{ border-left-color: {t['warning']}; }}
#toast_info {{ border-left-color: {t['info']}; }}
#toast_title {{ font-size: {FONT_TITLE}px; font-weight: {WEIGHT_TITLE}; color: {t['text0']}; }}
#toast_text {{ font-size: {FONT_CAPTION}px; font-weight: {WEIGHT_BODY}; color: {t['text2']}; }}

/* ── Fenêtre flottante ────────────────────────────────────────────── */
#float_win {{
    background: {t['bg2']}; border: {BORDER}px solid {bds};
    border-radius: {RADIUS['md']}px;
}}
#float_head {{
    background: {t['bg0']}; border-bottom: {BORDER}px solid {bd};
    border-top-left-radius: {RADIUS['md']}px;
    border-top-right-radius: {RADIUS['md']}px;
}}
#float_row {{ background: transparent; border-radius: {RADIUS['sm']}px; }}
#float_row:hover {{ background: {t['bg4']}; }}
#float_list {{ background: transparent; }}
#float_url {{
    background: {t['bg3']}; border: {BORDER}px solid {bd};
    border-radius: {RADIUS['sm']}px; padding: 0 {SPACE['md']}px;
    font-size: {FONT_CAPTION}px; color: {t['text0']};
    min-height: {HEIGHT['control']}px;
}}
#float_url:focus {{ border: {FOCUS}px solid {ring}; }}
#float_url[invalid="true"] {{ border: {BORDER}px solid {t['error']}; }}
#float_url[valid="true"] {{ border: {BORDER}px solid {t['success']}; }}
#console {{
    background: {t['bg0']}; color: {t['text1']};
    border: {BORDER}px solid {bd}; border-radius: {RADIUS['sm']}px;
    font-family: {MONO_STACK}; font-size: {FONT_CAPTION}px;
}}

/* ── Modales ──────────────────────────────────────────────────────── */
QDialog {{ border-radius: {RADIUS['lg']}px; }}
#dialog_body {{
    background: {t['bg2']}; border: {BORDER}px solid {bds};
    border-radius: {RADIUS['lg']}px;
}}
#shortcut_overlay {{ background: {alpha(t['bg0'], 0.6)}; }}
#shortcut_key {{
    background: {t['bg4']}; color: {t['text1']};
    border-radius: {RADIUS['sm'] - 2}px; padding: 4px {SPACE['sm']}px;
    font-family: {MONO_STACK}; font-size: {FONT_CAPTION}px;
    font-weight: {WEIGHT_TITLE};
}}
QSplitter::handle {{ background: {bd}; width: 1px; }}
QGroupBox {{
    border: {BORDER}px solid {bd}; border-radius: {RADIUS['md']}px;
    margin-top: {SPACE['md']}px; padding-top: {SPACE['md']}px;
    font-weight: {WEIGHT_TITLE};
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: {SPACE['md']}px;
    padding: 0 {SPACE['xs']}px; color: {t['text2']};
}}
QMessageBox {{ background: {t['bg2']}; }}
QMessageBox QLabel {{ color: {t['text0']}; }}
"""


def write_stylesheet(path: str = None, theme_key: str = None) -> Path:
    """Écrit le QSS généré (par défaut ``style.qss`` à côté de ce module)."""
    target = Path(path) if path else Path(__file__).resolve().parent / "style.qss"
    target.write_text(build_stylesheet(theme_key), encoding="utf-8")
    return target


# ═══════════════════════════════════════════════════════════════════════════
#  6. Icônes — famille unique Lucide (SVG 24×24, trait 2 px)
# ═══════════════════════════════════════════════════════════════════════════

LUCIDE = {
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
                '<path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
              '<path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
    "play": '<path d="M6 4.5 19 12 6 19.5z"/>',
    "pause": '<rect x="6" y="4" width="4" height="16" rx="1"/>'
             '<rect x="14" y="4" width="4" height="16" rx="1"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><path d="M2 12h20"/>'
             '<path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    "puzzle": '<path d="M10 3.5h4a1 1 0 0 1 1 1V7a1.5 1.5 0 1 0 3 0v8a1 1 0 0 1-1 1h-2.5'
              'a1.5 1.5 0 1 1 0 3H7a1 1 0 0 1-1-1v-4.5a1.5 1.5 0 1 1 0-3H8.5"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06'
            'a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21'
            'a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06'
            'a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3'
            'a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06'
            'a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.6a1.65 1.65 0 0 0 1-1.51V3'
            'a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06'
            'a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21'
            'a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-up": '<path d="m18 15-6-6-6 6"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "film": '<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M7 3v18"/><path d="M17 3v18"/>'
            '<path d="M2 12h20"/><path d="M2 7.5h5"/><path d="M17 7.5h5"/>'
            '<path d="M2 16.5h5"/><path d="M17 16.5h5"/>',
    "music": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "list": '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/>'
            '<path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/>',
    "folder": '<path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9'
              'A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/>',
    "external": '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
                '<path d="M15 3h6v6"/><path d="M10 14 21 3"/>',
    "copy": '<rect x="9" y="9" width="13" height="13" rx="2"/>'
            '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "trash": '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/>'
             '<path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "alert": '<path d="m21.7 18-8-14a2 2 0 0 0-3.4 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3Z"/>'
             '<path d="M12 9v4"/><path d="M12 17h.01"/>',
    "inbox": '<path d="M22 12h-6l-2 3h-4l-2-3H2"/>'
             '<path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89'
             'A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
            '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "window": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M10 4v4"/>'
              '<path d="M2 8h20"/><path d="M6 4v4"/>',
    "power": '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><path d="M12 2v10"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "filter": '<path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3z"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="2"/>'
             '<circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/>',
    "arrow-left": '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
    "arrow-right": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/>'
           '<circle cx="12" cy="12" r="3"/>',
    "key": '<path d="M12.6 11.4a6 6 0 1 0-8.5 8.5 6 6 0 0 0 8.5-8.5z"/>'
           '<path d="m15 9 6 6"/><path d="m18 6 3 3"/>',
}

_ICON_CACHE: dict = {}


def _svg_markup(name: str, color: str, stroke: float = 2.0) -> str:
    body = LUCIDE.get(name) or LUCIDE["download"]
    fill = "none"
    if name in ("play",):
        fill = color
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            f'fill="{fill}" stroke="{color}" stroke-width="{stroke}" '
            'stroke-linecap="round" stroke-linejoin="round">' + body + "</svg>")


def _fallback_glyph(name: str, color: str) -> QIcon:
    """Repli quand QtSvg manque : le glyphe Lucide est tracé à la main."""
    pix = QPixmap(48, 48)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    from PySide6.QtGui import QPen
    pen = QPen(QColor(color))
    pen.setWidthF(2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(8, 8, 32, 32))
    p.drawLine(24, 8, 24, 26)
    p.drawLine(16, 20, 24, 28)
    p.drawLine(32, 20, 24, 28)
    p.end()
    pix.setDevicePixelRatio(2.0)
    return QIcon(pix)


def icon(name: str, color: str = None, size: int = HEIGHT["icon"]) -> QIcon:
    """Icône Lucide monochrome, nette à 100 %, 125 % et 150 %."""
    color = color or T("text2")
    key = (name, color, size)
    hit = _ICON_CACHE.get(key)
    if hit is not None:
        return hit
    if QSvgRenderer is None:
        ico = _fallback_glyph(name, color)
        _ICON_CACHE[key] = ico
        return ico

    dpr = 2.0
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(_svg_markup(name, color).encode("utf-8"))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    pix.setDevicePixelRatio(dpr)
    ico = QIcon(pix)
    _ICON_CACHE[key] = ico
    return ico


def app_icon(size: int = 64) -> QIcon:
    """Icône d'application : glyphe de téléchargement sur un carré accent."""
    key = ("__app__", size)
    hit = _ICON_CACHE.get(key)
    if hit is not None:
        return hit
    dpr = 2.0
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pal = theme()
    p.setBrush(QColor(pal["accent"]))
    p.setPen(Qt.PenStyle.NoPen)
    radius = size * dpr * 0.24
    p.drawRoundedRect(QRectF(0, 0, size * dpr, size * dpr), radius, radius)
    glyph = icon("download", pal["accent_text"], int(size * 0.62)).pixmap(
        int(size * 0.62 * dpr), int(size * 0.62 * dpr))
    glyph.setDevicePixelRatio(dpr)
    offset = (size - glyph.width() / dpr) / 2
    p.drawPixmap(int(offset * dpr), int(offset * dpr), glyph)
    p.end()
    pix.setDevicePixelRatio(dpr)
    ico = QIcon(pix)
    _ICON_CACHE[key] = ico
    return ico


def clear_icon_cache() -> None:
    _ICON_CACHE.clear()


# ═══════════════════════════════════════════════════════════════════════════
#  7. Effets — ombres et transitions
# ═══════════════════════════════════════════════════════════════════════════

def shadow(widget: QWidget, blur: int = SHADOW["blur"], dy: int = SHADOW["dy"],
           alpha_: float = SHADOW["alpha"]) -> QGraphicsDropShadowEffect:
    """Ombre portée (QSS n'a pas ``box-shadow``). À utiliser avec parcimonie."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    color = QColor(0, 0, 0)
    color.setAlphaF(alpha_)
    effect.setColor(color)
    widget.setGraphicsEffect(effect)
    return effect


def fade_in(widget: QWidget, duration: int = DURATION["base"]) -> QPropertyAnimation:
    """Apparition en fondu (150-200 ms) — les états ne claquent pas."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


def animate(widget: QWidget, prop: bytes, start, end, duration: int = DURATION["base"],
            easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic) -> QPropertyAnimation:
    """Transition générique (largeur de barre latérale, opacité, géométrie…)."""
    anim = QPropertyAnimation(widget, prop, widget)
    anim.setDuration(duration)
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.setEasingCurve(easing)
    anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


if __name__ == "__main__":                     # pragma: no cover
    written = write_stylesheet()
    print(f"style.qss généré ({written.stat().st_size} octets) — thème {CURRENT_THEME}")
