"""
PyDM Ultimate v4.2 — Constants & Paths

Ce module doit rester importable SANS PySide6 : il est importé par
bootstrap.py avant l'installation des dépendances dans certains cas.
Aucune dépendance UI ici.
"""

import re
from pathlib import Path

# ── App meta ─────────────────────────────────────────────────────
APP_NAME    = "PyDM Ultimate"
APP_VERSION = "4.3"

# ── Directories ──────────────────────────────────────────────────
# On garde volontairement le chemin historique ~/.pydm_ultimate :
#  • QStandardPaths.writableLocation(AppDataLocation) retourne un chemin
#    incohérent tant qu'aucune QApplication n'a défini app/org name
#    (souvent "python3" sur Linux → ~/.local/share/python3).
#  • Cela casserait la migration des données des utilisateurs existants.
APP_DIR     = Path.home() / ".pydm_ultimate"
LOG_DIR     = APP_DIR / "logs"
TEMP_DIR    = APP_DIR / "temp"
WEB_DIR     = APP_DIR / "web"
EXT_DIR     = APP_DIR / "browser_extension"
CHROME_DIR  = EXT_DIR / "chrome"
FIREFOX_DIR = EXT_DIR / "firefox"

CONFIG_FILE  = APP_DIR / "settings.json"
DOWNLOADS_DB = APP_DIR / "downloads.json"
HISTORY_FILE = APP_DIR / "history.json"
HISTORY_DB   = APP_DIR / "history.sqlite"      # nouveau (SQLite)
KNOWN_HOSTS  = APP_DIR / "known_hosts"         # clés d'hôte SFTP (TOFU)

for _d in (APP_DIR, LOG_DIR, TEMP_DIR, WEB_DIR, CHROME_DIR, FIREFOX_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# ── File categories ──────────────────────────────────────────────
FILE_CATEGORIES = {
    "Video":      {"extensions": [".mp4", ".mkv", ".avi", ".mov", ".wmv",
                                  ".flv", ".webm", ".m4v", ".mpg", ".3gp", ".ts"],
                   "icon": "🎬"},
    "Music":      {"extensions": [".mp3", ".flac", ".wav", ".aac", ".ogg",
                                  ".wma", ".m4a", ".opus", ".aiff"],
                   "icon": "🎵"},
    "Documents":  {"extensions": [".pdf", ".doc", ".docx", ".xls", ".xlsx",
                                  ".ppt", ".pptx", ".txt", ".rtf", ".epub"],
                   "icon": "📄"},
    "Programs":   {"extensions": [".exe", ".msi", ".dmg", ".deb", ".rpm",
                                  ".apk", ".pkg", ".sh", ".bat"],
                   "icon": "⚙️"},
    "Compressed": {"extensions": [".zip", ".rar", ".7z", ".tar", ".gz",
                                  ".bz2", ".xz", ".iso", ".tgz"],
                   "icon": "📦"},
    "Images":     {"extensions": [".jpg", ".jpeg", ".png", ".gif", ".bmp",
                                  ".svg", ".webp", ".ico", ".tiff"],
                   "icon": "🖼️"},
    "Other":      {"extensions": [], "icon": "📁"},
}


# ── Platform URL patterns ────────────────────────────────────────
PLATFORM_PATTERNS = {
    "youtube": [
        r'(https?://)?(www\.)?(youtube\.com/watch\?.*v=[\w-]{11})',
        r'(https?://)?(www\.)?youtu\.be/[\w-]{11}',
        r'(https?://)?(www\.)?youtube\.com/shorts/[\w-]{11}',
        r'(https?://)?(www\.)?youtube\.com/playlist\?list=[\w-]+',
        r'(https?://)?(www\.)?youtube\.com/@[\w.-]+',
        r'(https?://)?(www\.)?youtube\.com/channel/[\w-]+',
    ],
    "facebook": [
        r'https?://(www\.|m\.|web\.)?facebook\.com/.+',
        r'https?://(www\.)?fb\.watch/.+',
        r'https?://(www\.)?fb\.com/.+',
    ],
    "pinterest": [
        r'https?://(www\.)?pinterest\.\w{2,3}(\.\w{2})?/pin/[\w-]+',
        r'https?://pin\.it/[\w-]+',
        r'https?://(www\.)?pinterest\.\w{2,3}(\.\w{2})?/[\w-]+/',
    ],
    "instagram": [
        r'https?://(www\.)?instagram\.com/(p|reel|tv|stories)/[\w-]+',
        r'https?://(www\.)?instagram\.com/[\w.]+/',
    ],
    "tiktok": [
        r'https?://(www\.)?tiktok\.com/@[\w.]+/video/\d+',
        r'https?://vm\.tiktok\.com/[\w-]+',
    ],
}


# ── YouTube quality / format lists (source unique de vérité) ────
# SOURCE UNIQUE DE VÉRITÉ : les pages (Téléchargements, YouTube, Réseaux
# sociaux, Paramètres) et les moteurs doivent utiliser ces tables.
# (libellé affiché, hauteur en pixels ; None = meilleure qualité disponible)
VIDEO_QUALITY_CHOICES = [
    ("Meilleure qualité", None),
    ("4320p (8K)",        4320),
    ("2160p (4K)",        2160),
    ("1440p (2K)",        1440),
    ("1080p (Full HD)",   1080),
    ("720p (HD)",         720),
    ("480p",              480),
    ("360p",              360),
    ("240p",              240),
    ("144p",              144),
]
AUDIO_QUALITY_CHOICES = [
    ("320 kbps", 320), ("256 kbps", 256), ("192 kbps", 192),
    ("128 kbps", 128), ("96 kbps", 96), ("64 kbps", 64),
]
VIDEO_QUALITIES = [label for label, _ in VIDEO_QUALITY_CHOICES]
AUDIO_QUALITIES = [label for label, _ in AUDIO_QUALITY_CHOICES]
VIDEO_FORMATS   = ['MP4', 'MKV', 'WEBM', 'MOV']
AUDIO_FORMATS   = ['MP3', 'M4A', 'FLAC', 'WAV', 'AAC', 'OPUS']

_BEST_WORDS = {"", "best", "best available", "meilleure qualité", "meilleure",
               "max", "qualité maximale"}


def quality_height(value) -> "int | None":
    """Hauteur cible en pixels, ou None pour « meilleure disponible ».

    Accepte les libellés d'UI ("1080p (Full HD)"), les valeurs de config
    ("best", "Meilleure qualité"), les entiers et None. Utilisé à la fois par
    le moteur vidéo et par la détection de doublons : c'est ce qui garantit
    que "1080p" et "1080p (Full HD)" désignent le MÊME téléchargement.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value or None
    q = str(value).strip().lower()
    if not q or q in _BEST_WORDS:
        return None
    m = re.search(r"(\d{3,4})", q)
    return int(m.group(1)) if m else None


# Alias explicite : la « clé » de comparaison des téléchargements vidéo.
quality_key = quality_height

COMMON_SUBTITLE_LANGS = [
    ("en", "English"), ("fr", "Français"), ("es", "Español"), ("de", "Deutsch"),
    ("it", "Italiano"), ("pt", "Português"), ("ru", "Русский"), ("ja", "日本語"),
    ("ko", "한국어"), ("zh-Hans", "中文 (简体)"), ("ar", "العربية"), ("hi", "हिन्दी"),
    ("nl", "Nederlands"), ("tr", "Türkçe"), ("pl", "Polski"),
]


# ── Default settings (dict unique, pas d'update après coup) ─────
DEFAULT_SETTINGS = {
    # ── Général ────────────────────────────────────────────────
    "max_concurrent_downloads": 3,
    "default_segments":         8,
    "download_directory":       str(Path.home() / "Downloads" / "PyDM_Ultimate"),
    "auto_categorize":          True,
    "clipboard_monitoring":     True,
    "speed_limit_enabled":      False,
    "speed_limit_kbps":         0,
    "theme":                    "midnight",
    "min_segment_size_kb":      256,
    "connection_timeout":       30,
    "retry_attempts":           5,
    "verify_ssl":               True,
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),

    # ── Services intégrés ──────────────────────────────────────
    "browser_intercept_enabled": True,
    "browser_intercept_port":    9876,
    "web_dashboard_enabled":     True,
    "web_dashboard_port":        8080,
    "web_dashboard_lan":         False,   # False = 127.0.0.1 uniquement
    "api_token":                 "",      # généré au premier lancement
    "system_tray_enabled":       True,
    "minimize_to_tray":          True,

    # ── Vidéo (générique, utilisé par la page Téléchargements) ─
    "video_default_quality": "Meilleure qualité",
    "video_extract_audio":   False,

    # ── YouTube ────────────────────────────────────────────────
    "yt_video_quality":          "1080p (Full HD)",
    "yt_video_format":           "MP4",
    "yt_audio_quality":          "320 kbps",
    "yt_audio_format":           "MP3",
    "yt_sponsorblock":           True,
    "yt_sponsorblock_categories": ["sponsor", "selfpromo", "interaction"],
    "yt_embed_thumbnail":        True,
    "yt_write_subs":             False,
    "yt_sub_lang":               "en",
    "yt_preferred_audio_lang":   "fr,en",
    "yt_embed_chapters":         False,
    "yt_write_description":      False,
    "yt_use_download_archive":   False,
    "yt_prefer_playlist_folder": True,

    # ── Réseaux sociaux ────────────────────────────────────────
    "pinterest_output_dir": str(Path.home() / "Pinterest_Downloads"),
    "fb_output_dir":        str(Path.home() / "Facebook_Downloads"),
    "ig_output_dir":        str(Path.home() / "Instagram_Downloads"),
    "tiktok_output_dir":    str(Path.home() / "TikTok_Downloads"),

    # ── Réseau ─────────────────────────────────────────────────
    "proxy":               "",
    "cookie_file":         "",
    "browser_cookies":     "",

    # ── Reprise automatique & notifications ────────────────────
    "auto_retry_failed":     True,
    "auto_retry_max":        3,
    "auto_retry_delay":      30,
    "float_window_visible":  True,
    "desktop_notifications": True,

    # ── Avancé ─────────────────────────────────────────────────
    "use_aria2c": False,
}
