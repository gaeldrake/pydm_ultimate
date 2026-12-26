"""
PyDM Ultimate v4.2 — Utilitaires YouTube / erreurs (fonctions pures, sans Qt ni I/O)
"""
import re
from typing import List, Optional, Tuple


# ── URL ─────────────────────────────────────────────────────────

_YT_PATTERNS = [
    r'^(https?://)?(www\.|m\.|music\.)?youtube\.com/watch\?.*v=[\w-]{11}',
    r'^(https?://)?(www\.)?youtube\.com/shorts/[\w-]{11}',
    r'^(https?://)?(www\.)?youtu\.be/[\w-]{11}',
    r'^(https?://)?(www\.)?youtube\.com/live/[\w-]{11}',
    r'^(https?://)?(www\.|m\.|music\.)?youtube\.com/playlist\?list=[\w-]+',
    r'^(https?://)?(www\.)?youtube\.com/@[\w.-]+(/.*)?$',
    r'^(https?://)?(www\.)?youtube\.com/channel/[\w-]+',
    r'^(https?://)?(www\.)?youtube\.com/c/[\w-]+',
    r'^(https?://)?(www\.)?youtube\.com/user/[\w-]+',
]


def validate_url(url: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return any(re.match(p, url) for p in _YT_PATTERNS)


def is_playlist_url(url: str) -> bool:
    return bool(
        re.search(r'[?&]list=', url)
        or re.search(r'youtube\.com/(playlist|channel|c/|user/|@)', url)
    )


_ID_PATTERNS = [
    r'[?&]v=([\w-]{11})(?:[&#]|$)',
    r'youtu\.be/([\w-]{11})(?:[?&#/]|$)',
    r'/(?:shorts|live|embed)/([\w-]{11})(?:[?&#/]|$)',
]


def extract_video_id(url: str) -> Optional[str]:
    for p in _ID_PATTERNS:
        m = re.search(p, url)
        if m:
            return m.group(1)
    return None


# ── Playlist items ──────────────────────────────────────────────

def compress_indices_to_playlist_items(indices: List[int]) -> str:
    """[0,1,2,4,8,9,10] -> "1-3,5,9-11"  (yt-dlp playlist_items, 1-based)."""
    if not indices:
        return ""
    idx = sorted(set(i + 1 for i in indices))
    ranges = []
    start = prev = idx[0]
    for n in idx[1:]:
        if n == prev + 1:
            prev = n
            continue
        ranges.append(f"{start}-{prev}" if start != prev else f"{start}")
        start = prev = n
    ranges.append(f"{start}-{prev}" if start != prev else f"{start}")
    return ",".join(ranges)


def normalize_playlist_items(spec: str) -> str:
    """« 1-3, 5 , 9-11 » -> « 1-3,5,9-11 » (espaces tolérés, y compris autour
    des virgules et des tirets). Retourne "" si la spécification est vide."""
    spec = re.sub(r"\s+", "", spec or "")
    spec = re.sub(r"(?<=\d)-(?=\d)", "-", spec)
    return spec


def validate_playlist_items(spec: str) -> bool:
    """Valide une spécification du type "1-3,5,9-11" (vide = tout).

    Les espaces sont tolérés ; un intervalle inversé ("9-3") est refusé.
    """
    spec = normalize_playlist_items(spec)
    if not spec:
        return True
    if not re.fullmatch(r"\d+(-\d+)?(,\d+(-\d+)?)*", spec):
        return False
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            if int(a) < 1 or int(b) < int(a):
                return False
        elif int(part) < 1:
            return False
    return True


def flatten_entries(entries: list) -> list:
    flat = []
    for e in (entries or []):
        if not e:
            continue
        if e.get("_type") == "playlist" or e.get("entries") is not None:
            flat.extend(flatten_entries(e.get("entries", []) or []))
        else:
            flat.append(e)
    return flat


# ── Timecode ────────────────────────────────────────────────────

def parse_timecode(tc: str) -> Optional[int]:
    tc = re.sub(r"\s+", "", tc or "")
    if not tc:
        return None
    try:
        parts = [int(p) for p in tc.split(":")]
    except ValueError:
        return None
    if len(parts) > 3 or any(p < 0 for p in parts):
        return None
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


# ── Classification des erreurs ──────────────────────────────────
# Chaque entrée : (regex sur le message BRUT, message FR, réessayable ?)

_ERRORS = [
    (r'Sign in to confirm your age|age[- ]restrict',
     "Vidéo avec restriction d'âge — utilisez les cookies du navigateur", False),
    (r'Private video|\bprivate\b',
     "Vidéo privée — connexion requise", False),
    (r'Video unavailable|has been removed|no longer available|This video is not available|HTTP Error 410',
     "Vidéo indisponible ou supprimée", False),
    (r'copyright',
     "Bloqué pour cause de droits d'auteur", False),
    (r'HTTP Error 404|HTTP 404|404 Not Found',
     "Ressource introuvable (404) — vérifiez l'URL", False),
    (r'HTTP Error 401|HTTP 401|HTTP Error 407|HTTP 407',
     "Authentification requise", False),
    (r'HTTP Error 429|HTTP 429|Too Many Requests',
     "Trop de requêtes (429) — nouvel essai plus tard", True),
    (r'HTTP Error 403|HTTP 403',
     "Accès refusé (403) — blocage possible", True),
    (r'HTTP Error 5\d\d|HTTP 5\d\d',
     "Erreur du serveur distant — nouvel essai", True),
    (r'BadHostKey|host key|Host key',
     "Clé d'hôte SSH modifiée — connexion refusée (risque d'interception)", False),
    (r"AuthenticationException|Authentication failed|got 530|\b530\b",
     "Identifiants refusés par le serveur", False),
    (r'got 550|\b550\b|No such file|NoSuchFile|Errno 2',
     "Fichier introuvable sur le serveur", False),
    (r'Espace disque|No space left|Disk quota',
     "Espace disque insuffisant", False),
    (r'ffmpeg|ffprobe',
     "Erreur FFmpeg — vérifiez que FFmpeg est installé et dans le PATH", False),
    (r'Cancelled by user|Annulé',
     "Annulé par l'utilisateur", False),
    (r'Unsupported URL',
     "URL non prise en charge", False),
    (r'is not a valid URL|Invalid URL|URL invalide',
     "URL invalide", False),
    (r'no formats|Requested format is not available',
     "Aucun format téléchargeable pour ces réglages", False),
    (r'certificate verify|CERTIFICATE_VERIFY|SSLError|SSLCertVerification|WRONG_VERSION_NUMBER|self[- ]signed',
     "Erreur de certificat SSL — désactivez « Vérifier SSL » si le site est de confiance", False),
    (r'timed out|timeout|Timeout|TimeoutError',
     "Délai dépassé — nouvel essai", True),
    (r'urlopen error|Network|network|Connection(Refused|Reset|Aborted)|Connection (refused|reset|aborted|error)|'
     r'Connect call failed|Errno 111|Errno 104|Errno 110|Errno 113|'
     r'Remote end closed|Server disconnected|Cannot connect|ClientConnector|'
     r'ClientPayload|Name or service not known|getaddrinfo|Temporary failure|'
     r'Incomplete|incomplet|EOF|Broken pipe',
     "Erreur réseau — vérifiez votre connexion", True),
    (r'Permission denied|Access is denied|Errno 13',
     "Permission refusée sur le dossier de destination", False),
]


def classify_error(raw: str) -> Tuple[str, bool]:
    """(message lisible en français, l'erreur est-elle réessayable ?)"""
    if not raw:
        return "Erreur inconnue", False
    for pattern, friendly, retry in _ERRORS:
        if re.search(pattern, raw, re.IGNORECASE):
            return friendly, retry
    cleaned = re.sub(r'^ERROR:\s*', '', raw, flags=re.IGNORECASE).strip()
    return (cleaned[:160] if cleaned else "Échec du téléchargement"), False


def friendly_error(raw: str) -> str:
    return classify_error(raw)[0]


def is_retryable(raw: str) -> bool:
    """À appliquer sur le message BRUT (pas sur le message converti)."""
    return classify_error(raw)[1]


# ── Langues audio ───────────────────────────────────────────────

def get_available_audio_languages(video_info: dict) -> List[str]:
    if not video_info:
        return []
    langs = set()
    for f in (video_info.get("formats") or []):
        if f.get("vcodec") not in (None, "none"):
            continue
        lang = f.get("language")
        if lang:
            langs.add(lang)
    return sorted(langs)


def build_audio_format_selector(preferred_langs: List[str], base: str = "bestaudio") -> str:
    parts = []
    for lang in preferred_langs:
        lang = (lang or "").strip()
        if not lang or lang.lower() == "original":
            continue
        parts.append(f"{base}[language^={lang}]")
    parts.append(base)
    return "/".join(parts)
