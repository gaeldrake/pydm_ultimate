"""
PyDM Ultimate v4.2 — Themes & Stylesheet

Six thèmes : midnight, ocean, dracula, light, obsidian, ash.
Chaque thème expose les mêmes clés :
  • Fond & texte      : bg0..bg4, text0..text3, border
  • Couleurs sémantiques : accent, accent2, success, warning, error, info
  • Type de média     : video, audio, playlist  (utilisées par les pills)
  • Nom affiché       : name                    (utilisé par les combos de thème)
"""

THEMES = {
    # ── Midnight ──────────────────────────────────────────────
    "midnight": {
        "name": "Midnight",
        "bg0": "#080b12", "bg1": "#0d1117", "bg2": "#161b22",
        "bg3": "#21262d", "bg4": "#30363d",
        "accent": "#ff4757", "accent2": "#ff6b81",
        "success": "#3fb950", "warning": "#d29922",
        "error": "#f85149", "info": "#58a6ff",
        "text0": "#f0f6fc", "text1": "#c9d1d9",
        "text2": "#8b949e", "text3": "#484f58",
        "border": "#30363d",
        "video": "#ff4757", "audio": "#58a6ff", "playlist": "#bc8cff",
    },

    # ── Ocean ─────────────────────────────────────────────────
    "ocean": {
        "name": "Ocean",
        "bg0": "#0a0f1e", "bg1": "#0f1829", "bg2": "#162035",
        "bg3": "#1e2d47", "bg4": "#263a5a",
        "accent": "#00b4d8", "accent2": "#48cae4",
        "success": "#06d6a0", "warning": "#ffd166",
        "error": "#ef476f", "info": "#4cc9f0",
        "text0": "#e8f4fd", "text1": "#b8d4e8",
        "text2": "#7098ba", "text3": "#3d6080",
        "border": "#1e3a55",
        "video": "#00b4d8", "audio": "#06d6a0", "playlist": "#7b2d8b",
    },

    # ── Dracula ───────────────────────────────────────────────
    "dracula": {
        "name": "Dracula",
        "bg0": "#191a21", "bg1": "#1e1f29", "bg2": "#282a36",
        "bg3": "#343746", "bg4": "#44475a",
        "accent": "#ff79c6", "accent2": "#ff92d0",
        "success": "#50fa7b", "warning": "#f1fa8c",
        "error": "#ff5555", "info": "#8be9fd",
        "text0": "#f8f8f2", "text1": "#e2e2dc",
        "text2": "#bd93f9", "text3": "#6272a4",
        "border": "#44475a",
        "video": "#ff79c6", "audio": "#8be9fd", "playlist": "#bd93f9",
    },

    # ── Light ─────────────────────────────────────────────────
    "light": {
        "name": "Light",
        "bg0": "#f8f9fa", "bg1": "#f1f3f4", "bg2": "#e8eaed",
        "bg3": "#dadce0", "bg4": "#bdc1c6",
        "accent": "#d93025", "accent2": "#ea4335",
        "success": "#188038", "warning": "#e37400",
        "error": "#c5221f", "info": "#1a73e8",
        "text0": "#202124", "text1": "#3c4043",
        "text2": "#5f6368", "text3": "#9aa0a6",
        "border": "#dadce0",
        "video": "#d93025", "audio": "#1a73e8", "playlist": "#7627bb",
    },

    # ── Obsidian ──────────────────────────────────────────────
    "obsidian": {
        "name": "Obsidian",
        "bg0": "#0a0a0a", "bg1": "#111111", "bg2": "#1a1a1a",
        "bg3": "#242424", "bg4": "#2e2e2e",
        "accent": "#e63946", "accent2": "#ff6b6b",
        "success": "#00cc66", "warning": "#ffaa00",
        "error": "#ff3333", "info": "#4a90d9",
        "text0": "#ffffff", "text1": "#cccccc",
        "text2": "#888888", "text3": "#444444",
        "border": "#2a2a2a",
        "video": "#e63946", "audio": "#4a90d9", "playlist": "#a855f7",
    },

    # ── Ash (alias clair de Light) ────────────────────────────
    "ash": {
        "name": "Ash (Light)",
        "bg0": "#f8f9fa", "bg1": "#f1f3f4", "bg2": "#e8eaed",
        "bg3": "#dadce0", "bg4": "#bdc1c6",
        "accent": "#d93025", "accent2": "#ea4335",
        "success": "#188038", "warning": "#e37400",
        "error": "#c5221f", "info": "#1a73e8",
        "text0": "#202124", "text1": "#3c4043",
        "text2": "#5f6368", "text3": "#9aa0a6",
        "border": "#dadce0",
        "video": "#d93025", "audio": "#1a73e8", "playlist": "#7627bb",
    },
}

CURRENT_THEME = "midnight"


def T(key: str, fallback: str = None) -> str:
    """Return the color for `key` in the current theme.
    Falls back to the same key in midnight, then to `#000000`.
    Never returns an aggressive red — safe to use for any style property.
    """
    if fallback is None:
        fallback = THEMES["midnight"].get(key, "#000000")
    return THEMES.get(CURRENT_THEME, THEMES["midnight"]).get(key, fallback)


# ── Icônes (coche, flèches) générées en PNG pur Python, une fois par couleur ──────────
import math
import struct
import zlib


def _write_png(path, size, painter, strength=1.0):
    ss, rows = 4, []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            cov = sum(painter((x + (i + .5) / ss), (y + (j + .5) / ss))
                      for i in range(ss) for j in range(ss)) / (ss * ss)
            row += bytes((255, 255, 255, int(255 * cov * strength)))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    path.write_bytes(png)


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _tri(px, py, a, b, c):
    def sgn(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    p = (px, py)
    d1, d2, d3 = sgn(p, a, b), sgn(p, b, c), sgn(p, c, a)
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))


def _icon_paths() -> dict:
    """Chemins (POSIX) des icônes blanches ; teintées via la couleur de fond du widget."""
    try:
        from constants import APP_DIR
        d = APP_DIR / "icons"
        d.mkdir(parents=True, exist_ok=True)
        shapes = {
            "check": lambda x, y: 1.0 if min(_seg_dist(x, y, 3.5, 8.5, 6.5, 11.5),
                                              _seg_dist(x, y, 6.5, 11.5, 12.5, 4.5)) < 1.1 else 0.0,
            "up":    lambda x, y: 1.0 if _tri(x, y, (3.5, 10.5), (8, 5.5), (12.5, 10.5)) else 0.0,
            "down":  lambda x, y: 1.0 if _tri(x, y, (3.5, 5.5), (12.5, 5.5), (8, 10.5)) else 0.0,
        }
        out = {}
        for name, fn in shapes.items():
            f = d / f"{name}.png"
            if not f.exists():
                _write_png(f, 16, fn, 1.0 if name == "check" else 0.6)
            out[name] = f.as_posix()
        return out
    except Exception:
        return {}



def alpha(color: str, a: float) -> str:
    """Couleur #RRGGBB + opacité → rgba() (Qt lit #RRGGBBAA comme #AARRGGBB : piège)."""
    c = color.lstrip("#")
    if len(c) != 6:
        return color
    return f"rgba({int(c[0:2], 16)},{int(c[2:4], 16)},{int(c[4:6], 16)},{int(a * 255)})"



def build_stylesheet(theme_key: str) -> str:
    t = THEMES.get(theme_key, THEMES["midnight"])
    ic = _icon_paths()
    check_img = f"image: url({ic['check']});" if ic else ""
    up_img = f"image: url({ic['up']});" if ic else ""
    down_img = f"image: url({ic['down']});" if ic else ""
    return f"""
/* ── Base ─────────────────────────────────────────────────── */
* {{ outline: none; }}
QWidget {{
    background-color: {t['bg1']}; color: {t['text1']};
    font-family: 'Segoe UI', 'SF Pro Display', system-ui, sans-serif;
    font-size: 13px;
    selection-background-color: {t['accent']}; selection-color: #ffffff;
}}
QMainWindow {{ background-color: {t['bg0']}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QScrollArea {{ border: none; }}

/* ── Scrollbars ───────────────────────────────────────────── */
QScrollBar:vertical {{ background: {t['bg2']}; width: 6px; border-radius: 3px; }}
QScrollBar::handle:vertical {{
    background: {t['bg4']}; border-radius: 3px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {t['accent']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: {t['bg2']}; height: 6px; border-radius: 3px; }}
QScrollBar::handle:horizontal {{ background: {t['bg4']}; border-radius: 3px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ── Inputs ───────────────────────────────────────────────── */
QLineEdit {{
    background-color: {t['bg3']}; border: 1.5px solid {t['border']};
    border-radius: 8px; padding: 8px 14px; color: {t['text0']}; font-size: 13px;
}}
QLineEdit:focus {{ border-color: {t['accent']}; background-color: {t['bg2']}; }}
QTextEdit {{
    background-color: {t['bg3']}; border: 1.5px solid {t['border']};
    border-radius: 8px; padding: 6px; color: {t['text1']};
}}
QTextEdit:focus {{ border-color: {t['accent']}; }}
QComboBox {{
    background-color: {t['bg3']}; border: 1.5px solid {t['border']};
    border-radius: 7px; padding: 6px 12px; color: {t['text1']}; min-width: 80px;
}}
QComboBox:hover {{ border-color: {t['accent']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background-color: {t['bg3']}; border: 1px solid {t['border']};
    border-radius: 6px; color: {t['text1']};
    selection-background-color: {t['accent']}; selection-color: #fff;
}}
QSpinBox {{
    background-color: {t['bg3']}; border: 1.5px solid {t['border']};
    border-radius: 7px; padding: 6px 10px; color: {t['text1']};
}}
QSpinBox:focus {{ border-color: {t['accent']}; }}
QCheckBox {{ color: {t['text1']}; spacing: 10px; }}
QCheckBox::indicator {{
    width: 18px; height: 18px; border: 1.5px solid {t['border']};
    border-radius: 4px; background: {t['bg3']};
}}
QCheckBox::indicator:checked {{
    background: {t['accent']}; border-color: {t['accent']}; {check_img}
}}
QSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 20px;
    border: none; border-top-right-radius: 6px; background: transparent;
}}
QSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 20px;
    border: none; border-bottom-right-radius: 6px; background: transparent;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {t['bg4']}; }}
QSpinBox::up-arrow {{ {up_img} width: 12px; height: 12px; }}
QSpinBox::down-arrow {{ {down_img} width: 12px; height: 12px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ {down_img} width: 12px; height: 12px; }}

/* ── Progress ─────────────────────────────────────────────── */
QProgressBar {{
    background-color: {t['bg3']}; border-radius: 4px;
    height: 6px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {t['accent']}, stop:1 {t['accent2']});
    border-radius: 4px;
}}

/* ── Tooltips / menus ─────────────────────────────────────── */
QToolTip {{
    background-color: {t['bg3']}; border: 1px solid {t['border']};
    color: {t['text0']}; padding: 6px 10px; border-radius: 6px;
    font-size: 12px;
}}
QMenu {{
    background: {t['bg3']}; border: 1px solid {t['border']};
    border-radius: 8px; padding: 4px;
}}
QMenu::item {{ padding: 7px 16px; border-radius: 5px; color: {t['text1']}; }}
QMenu::item:selected {{ background: {t['accent']}; color: #fff; }}

/* ── Tabs ─────────────────────────────────────────────────── */
QTabWidget::pane {{
    border: 1px solid {t['border']}; border-radius: 8px; background: {t['bg2']};
}}
QTabBar::tab {{
    background: {t['bg3']}; color: {t['text2']}; padding: 8px 18px;
    border-top-left-radius: 7px; border-top-right-radius: 7px;
    margin-right: 2px; font-weight: 600;
}}
QTabBar::tab:selected {{ background: {t['accent']}; color: #ffffff; }}
QTabBar::tab:hover:!selected {{ background: {t['bg4']}; color: {t['text0']}; }}

/* ── Tables & lists ───────────────────────────────────────── */
QTableWidget {{
    background-color: {t['bg2']}; border: 1px solid {t['border']};
    border-radius: 8px; gridline-color: {t['bg3']};
    alternate-background-color: {t['bg3']};
}}
QHeaderView::section {{
    background-color: {t['bg3']}; color: {t['text2']}; padding: 8px;
    border: none; font-weight: 700; font-size: 11px;
}}
QTableWidget::item {{ padding: 8px; border-bottom: 1px solid {t['bg3']}; }}
QTableWidget::item:selected {{
    background: {alpha(t['accent'], 0.28)}; color: {t['text0']};
}}
QListWidget {{
    background-color: {t['bg3']}; border: 1px solid {t['border']};
    border-radius: 8px; color: {t['text1']}; padding: 4px;
}}
QListWidget::item {{ padding: 4px 6px; border-radius: 4px; }}
QListWidget::item:selected {{
    background: {alpha(t['accent'], 0.13)}; color: {t['text0']};
}}

/* ── Group boxes / dialogs ───────────────────────────────── */
QGroupBox {{
    font-weight: bold; border: 1.5px solid {t['border']};
    border-radius: 8px; margin-top: 12px; padding-top: 10px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; left: 15px; padding: 0 5px;
    color: {t['text1']};
}}
QDialog {{ background-color: {t['bg2']}; }}
QMessageBox {{ background: {t['bg2']}; }}
QStatusBar {{
    background-color: {t['bg0']}; color: {t['text2']};
    border-top: 1px solid {t['border']};
}}

/* ── Sidebar ─────────────────────────────────────────────── */
#sidebar {{ background-color: {t['bg1']}; border-right: 1px solid {t['border']}; }}
#logo_title {{
    font-size: 18px; font-weight: 900; color: {t['text0']};
    letter-spacing: -1px;
}}
#logo_sub {{
    font-size: 11px; font-weight: 700; color: {t['accent']};
    letter-spacing: 2px;
}}
#nav_btn {{
    background: transparent; border: none; border-radius: 8px;
    color: {t['text2']}; text-align: left; padding: 10px 16px;
    font-size: 13px;
}}
#nav_btn:hover {{ background: {t['bg3']}; color: {t['text0']}; }}
#nav_btn_active {{
    background: {t['bg3']}; border: none; border-left: 3px solid {t['accent']};
    border-radius: 8px; color: {t['text0']}; text-align: left;
    padding: 10px 13px; font-size: 13px; font-weight: 700;
}}

/* ── Buttons ─────────────────────────────────────────────── */
#btn_primary {{
    background: {t['accent']}; color: #ffffff; border: none;
    border-radius: 8px; padding: 9px 20px; font-weight: 700; font-size: 13px;
}}
#btn_primary:hover {{ background: {t['accent2']}; }}
#btn_primary:pressed {{ background: {t['accent']}; }}
#btn_primary:disabled {{ background: {t['bg4']}; color: {t['text3']}; }}
#btn_secondary {{
    background: {t['bg3']}; color: {t['text1']};
    border: 1px solid {t['border']}; border-radius: 8px;
    padding: 8px 18px; font-weight: 600;
}}
#btn_secondary:hover {{
    background: {t['bg4']}; border-color: {t['accent']}; color: {t['text0']};
}}
#btn_secondary:pressed {{ background: {t['bg3']}; }}
#btn_danger {{
    background: transparent; color: {t['error']};
    border: 1px solid {t['error']}; border-radius: 8px;
    padding: 8px 18px; font-weight: 600;
}}
#btn_danger:hover {{ background: {t['error']}; color: #fff; }}
#btn_success {{
    background: {t['success']}; color: #000; border: none;
    border-radius: 8px; padding: 8px 18px; font-weight: 700;
}}
#btn_icon {{
    background: transparent; border: none; color: {t['text2']};
    border-radius: 6px; padding: 5px; font-size: 14px;
}}
#btn_icon:hover {{ background: {t['bg3']}; color: {t['text0']}; }}

/* ── Cards ───────────────────────────────────────────────── */
#card {{
    background-color: {t['bg2']}; border: 1px solid {t['border']};
    border-radius: 12px;
}}
#card_hover:hover {{
    background-color: {t['bg3']}; border-color: {t['accent']};
}}
#download_card {{
    background: {t['bg2']}; border: 1px solid {t['border']};
    border-radius: 10px; padding: 12px;
}}

/* ── Titles & labels ─────────────────────────────────────── */
#page_title {{
    font-size: 22px; font-weight: 800; color: {t['text0']};
    letter-spacing: -0.5px;
}}
#section_label {{
    font-size: 11px; font-weight: 700; color: {t['text3']};
    letter-spacing: 1.2px;
}}

/* ── URL bar (Start page) ────────────────────────────────── */
#url_bar {{
    background-color: {t['bg2']}; border: 2px solid {t['border']};
    border-radius: 10px; padding: 10px 16px;
    color: {t['text0']}; font-size: 14px;
}}
#url_bar:focus {{ border-color: {t['accent']}; background-color: {t['bg1']}; }}

/* ── Pills (status badges) ───────────────────────────────── */
#pill_success {{
    background: {alpha(t['success'], 0.13)}; color: {t['success']};
    border: 1px solid {alpha(t['success'], 0.27)}; border-radius: 12px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}}
#pill_warning {{
    background: {alpha(t['warning'], 0.13)}; color: {t['warning']};
    border: 1px solid {alpha(t['warning'], 0.27)}; border-radius: 12px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}}
#pill_error {{
    background: {alpha(t['error'], 0.13)}; color: {t['error']};
    border: 1px solid {alpha(t['error'], 0.27)}; border-radius: 12px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}}
#pill_info {{
    background: {alpha(t['info'], 0.13)}; color: {t['info']};
    border: 1px solid {alpha(t['info'], 0.27)}; border-radius: 12px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}}
#pill_playlist {{
    background: {alpha(t['playlist'], 0.13)}; color: {t['playlist']};
    border: 1px solid {alpha(t['playlist'], 0.27)}; border-radius: 12px;
    padding: 3px 10px; font-size: 11px; font-weight: 700;
}}

/* ── Drop zone ───────────────────────────────────────────── */
#drop_zone {{
    background-color: {t['bg3']}; border: 2px dashed {t['border']};
    border-radius: 10px;
}}
#drop_zone_active {{
    background-color: {alpha(t['accent'], 0.13)}; border: 2px dashed {t['accent']};
    border-radius: 10px;
}}

/* ── Floating mini-window ────────────────────────────────── */
#float_win {{
    background-color: {t['bg1']}; border: 1.5px solid {t['border']};
    border-radius: 14px;
}}

/* ── Keyboard shortcuts overlay ──────────────────────────── */
#shortcut_overlay {{
    background-color: {t['bg2']}; border: 1.5px solid {t['border']};
    border-radius: 14px;
}}
#shortcut_key {{
    background: {t['bg4']}; color: {t['text0']};
    border: 1px solid {t['border']}; border-radius: 5px;
    padding: 2px 8px; font-family: monospace; font-size: 12px; font-weight: 700;
}}
"""


def theme_display_name(theme_key: str) -> str:
    """Nom affiché d'un thème (pour les combos)."""
    return THEMES.get(theme_key, {}).get("name", theme_key.title())