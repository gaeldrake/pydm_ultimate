"""
PyDM Ultimate v4.2 — Cache d'infos yt-dlp (évite la double extraction).
TTL court : les URLs de formats YouTube expirent. Les valeurs sont copiées
à l'entrée ET à la sortie (yt-dlp mute les dicts qu'on lui passe).
"""
import copy
import threading
import time
from typing import Dict, Optional

_CACHE: Dict[str, tuple] = {}
_LOCK = threading.Lock()
TTL = 240


def get(url: str) -> Optional[dict]:
    with _LOCK:
        entry = _CACHE.get(url)
        if not entry:
            return None
        ts, info = entry
        if time.time() - ts > TTL:
            _CACHE.pop(url, None)
            return None
    try:
        return copy.deepcopy(info)
    except Exception:
        return None


def put(url: str, info: dict) -> None:
    if not info or info.get("entries") or not info.get("formats"):
        return          # playlists / infos incomplètes : jamais en cache
    try:
        snap = copy.deepcopy(info)
    except Exception:
        return
    with _LOCK:
        _CACHE[url] = (time.time(), snap)
        if len(_CACHE) > 200:
            for k, _ in sorted(_CACHE.items(), key=lambda kv: kv[1][0])[:50]:
                _CACHE.pop(k, None)


prime = put   # compat


def clear() -> None:
    with _LOCK:
        _CACHE.clear()
