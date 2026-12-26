"""
PyDM Ultimate v4.2 — Fonctions utilitaires (sans Qt)
"""

import os
import re
import shutil
import socket
from datetime import datetime
from email.message import Message
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote, urlparse

from constants import FILE_CATEGORIES, PLATFORM_PATTERNS
# Ré-exportés par commodité : les moteurs et certaines pages importent ces
# trois fonctions depuis `utils` (API historique conservée).
from services.youtube_utils import classify_error, friendly_error, is_retryable

_REEXPORTS = (classify_error, friendly_error, is_retryable)  # API historique


# ── Formatage ───────────────────────────────────────────────────

def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def format_size(size_bytes) -> str:
    size = _num(size_bytes)
    if size <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    idx = 0
    while size >= 1024 and idx < len(units) - 1:
        size /= 1024
        idx += 1
    return f"{size:.0f} B" if idx == 0 else f"{size:.1f} {units[idx]}"


fmt_bytes = format_size


def format_speed(bps) -> str:
    bps = _num(bps)
    return "0 B/s" if bps <= 0 else format_size(bps) + "/s"


def format_eta(seconds) -> str:
    s = int(_num(seconds))
    if s <= 0:
        return "—"
    if s > 86400:
        return f"{s // 86400}j {(s % 86400) // 3600}h"
    if s > 3600:
        return f"{s // 3600}h {(s % 3600) // 60}m"
    if s > 60:
        return f"{s // 60}m {s % 60}s"
    return f"{s}s"


def format_duration(seconds) -> str:
    s = int(_num(seconds))
    if s <= 0:
        return "--:--"
    h, m, sec = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


# ── CSV ─────────────────────────────────────────────────────────
# Excel/LibreOffice interprètent une cellule commençant par = + - @ comme une
# formule. Les noms de fichiers peuvent venir d'un serveur distant
# (Content-Disposition) : on neutralise systématiquement à l'export.
_CSV_RISK = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value) -> str:
    """Cellule CSV sûre : préfixe par une apostrophe toute amorce de formule."""
    s = "" if value is None else str(value)
    if s and s[0] in _CSV_RISK:
        return "'" + s
    return s


def fmt_views(v) -> str:
    v = int(_num(v))
    if v <= 0:
        return "0"
    if v >= 1_000_000_000: return f"{v / 1_000_000_000:.1f}B"
    if v >= 1_000_000:     return f"{v / 1_000_000:.1f}M"
    if v >= 1_000:         return f"{v / 1_000:.1f}K"
    return str(v)


# ── Noms de fichiers ────────────────────────────────────────────

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


# Caractères invisibles et de contrôle bidirectionnel : ils permettent de faire
# passer « photo\u202egnp.exe » pour « photo.png » dans l'explorateur.
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f"
                                    "\u202a\u202b\u202c\u202d\u202e"
                                    "\u2066\u2067\u2068\u2069\ufeff"), None)


def clean_filename(name: str, default: str = "fichier") -> str:
    """Nom de fichier sûr : jamais de chemin, ni caractères interdits."""
    if not name:
        return default
    name = name.replace("\\", "/").split("/")[-1]            # pas de traversal
    name = name.translate(_INVISIBLE)                        # pas de spoofing RTL
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", " ", name).strip(". ")
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    if len(name) > 180:                                      # garde l'extension
        stem, ext = os.path.splitext(name)
        name = stem[:180 - len(ext)] + ext
    return name or default


def filename_from_content_disposition(cd: str) -> Optional[str]:
    if not cd:
        return None
    msg = Message()
    msg["content-disposition"] = cd
    name = msg.get_filename()
    if not name:
        m = re.search(r"filename\*\s*=\s*[\w-]*'[\w-]*'([^;]+)", cd, re.IGNORECASE)
        if m:
            name = unquote(m.group(1).strip().strip('"'))
    return clean_filename(name, "") or None


def detect_filename(url: str, headers: dict = None) -> str:
    if headers:
        h = {k.lower(): v for k, v in headers.items()}
        name = filename_from_content_disposition(h.get("content-disposition", ""))
        if name:
            return name
    path = unquote(urlparse(url).path)
    name = clean_filename(os.path.basename(path.rstrip("/")), "")
    if not name:
        name = f"download_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    return name


def unique_path(path: str) -> str:
    """Retourne `path`, ou `path (1)`, `path (2)`… si le fichier existe déjà."""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(f"{stem} ({n}){ext}"):
        n += 1
    return f"{stem} ({n}){ext}"


def claim_unique_path(path: str) -> str:
    """Réserve ATOMIQUEMENT un nom libre (crée un fichier vide, O_EXCL).
    Deux téléchargements simultanés du même nom ne peuvent pas entrer en collision."""
    stem, ext = os.path.splitext(path)
    n = 0
    while True:
        cand = path if n == 0 else f"{stem} ({n}){ext}"
        try:
            fd = os.open(cand, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            os.close(fd)
            return cand
        except FileExistsError:
            n += 1


def detect_category(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for cat, info in FILE_CATEGORIES.items():
        if ext in info["extensions"]:
            return cat
    return "Other"


CATEGORY_DIRS = {"Video": "Videos", "Music": "Music", "Documents": "Documents",
                 "Programs": "Programs", "Compressed": "Compressed", "Images": "Images"}


def category_dir(base: str, category: str) -> str:
    """Sous-dossier de classement automatique (ou `base` si catégorie inconnue)."""
    sub = CATEGORY_DIRS.get(category)
    return os.path.join(base, sub) if sub else base


# ── URLs ────────────────────────────────────────────────────────

def is_valid_url(url: str) -> bool:
    try:
        url = (url or "").strip()
        if not url or re.search(r"\s", url):
            return False
        p = urlparse(url)
        return p.scheme in ("http", "https", "ftp", "sftp") and bool(p.hostname)
    except Exception:
        return False


def extract_urls(text: str) -> List[str]:
    """Extrait toutes les URLs valides d'un texte (une ou plusieurs lignes)."""
    out, seen = [], set()
    for tok in re.findall(r"(?:https?|ftp|sftp)://[^\s<>\"']+", text or ""):
        tok = tok.rstrip(".,;)")
        if is_valid_url(tok) and tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


def detect_platform(url: str) -> str:
    url = url.strip()
    for platform_name, patterns in PLATFORM_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url, re.IGNORECASE):
                return platform_name
    if re.match(r"(ftp|sftp)://", url, re.IGNORECASE):
        return "ftp"
    return "http"


def is_port_available(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            if os.name != "nt":                  # TIME_WAIT après un redémarrage de service
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
            return True
    except OSError:
        return False


# ── Disque ──────────────────────────────────────────────────────

def free_space(path: str) -> int:
    try:
        p = Path(path) if path else Path.home()
        while not p.exists() and p != p.parent:
            p = p.parent
        return shutil.disk_usage(p).free
    except Exception:
        return 1 << 62


def check_disk_space(path: str, needed: int = 50 * 1024 * 1024) -> bool:
    return free_space(path) > needed


def remove_files(paths) -> None:
    for p in paths:
        try:
            if p and os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
