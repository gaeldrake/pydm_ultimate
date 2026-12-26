"""
PyDM Ultimate v4.2 — File de liens YouTube (analyse des métadonnées avant téléchargement)

Corrections : plus de signal émis sous verrou (blocage de l'UI), identifiants de liens
fiables (playlist ≠ vidéo), ajout qui indique clairement « créé / déjà présent ».
"""

import hashlib
import logging
import threading
from collections import deque
from datetime import datetime
from queue import Empty, Queue as TQueue
from typing import Dict, List, Optional, Tuple

import yt_dlp
from PySide6.QtCore import QObject, QTimer, Signal

from models import LinkItem, LinkStatus
from services import info_cache
from services.youtube_utils import extract_video_id, friendly_error, is_playlist_url

logger = logging.getLogger("PyDM_Ultimate")
_STALL_SECONDS = 90


class _Quiet:
    def debug(self, m): pass
    def info(self, m): pass
    def warning(self, m): pass
    def error(self, m): logger.debug(m)


def link_key(url: str) -> str:
    import re
    m = re.search(r"[?&]list=([\w-]+)", url)
    vid = extract_video_id(url)
    if is_playlist_url(url) and m and ("youtube.com/playlist" in url or not vid):
        return "pl_" + m.group(1)
    if vid:
        return vid
    return "u_" + hashlib.sha1(url.encode()).hexdigest()[:16]


class LinkQueue(QObject):
    updated = Signal()

    def __init__(self, parent=None, max_parallel: int = 3):
        super().__init__(parent)
        self._links: Dict[str, LinkItem] = {}
        self._lock = threading.RLock()
        self._max_parallel = max_parallel
        self._pending: deque = deque()
        self._active: Dict[str, threading.Thread] = {}
        self._results: TQueue = TQueue()
        self._poll: Optional[QTimer] = None
        self._watch: Optional[QTimer] = None

    # ── Minuteries ───────────────────────────────────────────────

    def start_watchdog(self):
        if self._poll is not None:
            return
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._drain)
        self._poll.start(250)
        self._watch = QTimer(self)
        self._watch.timeout.connect(self._check_stalled)
        self._watch.start(10000)

    def _drain(self):
        changed = False
        while True:
            try:
                key, ok, info, err = self._results.get_nowait()
            except Empty:
                break
            self._apply(key, ok, info, err)
            changed = True
        if changed:
            self.updated.emit()

    def _apply(self, key, ok, info, err):
        with self._lock:
            self._active.pop(key, None)
            item = self._links.get(key)
            if item is not None:
                if ok and info:
                    item.status, item.error = LinkStatus.AVAILABLE, ""
                    item.title = info.get("title") or item.url
                    item.duration = info.get("duration") or 0
                    item.views = info.get("view_count") or 0
                    item.channel = info.get("uploader") or info.get("channel") or ""
                    item.video_info = info
                    entries = [e for e in (info.get("entries") or []) if e]
                    if info.get("entries") is not None:
                        item.is_playlist = True
                        item.playlist_count = int(info.get("playlist_count") or len(entries))
                        item.playlist_entries = [
                            {"id": e.get("id", ""), "title": e.get("title", ""),
                             "url": e.get("url") or e.get("webpage_url", "")} for e in entries]
                else:
                    item.status, item.error = LinkStatus.FAILED, err or "Échec de l'analyse"
                item.started_at = None
            self._dispatch_locked()
        if item is not None and ok and info and not item.is_playlist:
            info_cache.put(item.url, info)

    def _check_stalled(self):
        now, changed = datetime.now(), False
        with self._lock:
            for key, item in self._links.items():
                if (item.status == LinkStatus.PROCESSING and item.started_at
                        and (now - item.started_at).total_seconds() > _STALL_SECONDS):
                    item.status, item.error = LinkStatus.FAILED, "Délai dépassé (analyse > 90 s)"
                    self._active.pop(key, None)
                    changed = True
            if changed:
                self._dispatch_locked()
        if changed:
            self.updated.emit()

    # ── Analyse ──────────────────────────────────────────────────

    def _dispatch_locked(self):
        self._active = {k: t for k, t in self._active.items() if t.is_alive()}
        while len(self._active) < self._max_parallel and self._pending:
            key = self._pending.popleft()
            item = self._links.get(key)
            if item is None or item.status != LinkStatus.PENDING:
                continue
            item.status, item.started_at = LinkStatus.PROCESSING, datetime.now()
            t = threading.Thread(target=self._fetch, args=(key, item.url), daemon=True)
            self._active[key] = t
            t.start()

    def _fetch(self, key: str, url: str):
        ok, info, err = False, {}, ""
        try:
            opts = {"quiet": True, "no_warnings": True, "logger": _Quiet(), "socket_timeout": 20,
                    "extract_flat": "in_playlist", "noplaylist": not is_playlist_url(url)}
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False) or {}
            ok = bool(info)
            if not ok:
                err = "Aucune information"
        except Exception as e:
            err = friendly_error(str(e))
        self._results.put((key, ok, info, err))

    # ── API ──────────────────────────────────────────────────────

    def add_ex(self, url: str) -> Tuple[str, bool]:
        """(clé, créé). Un lien en échec déjà présent est relancé (créé=False)."""
        url = url.strip()
        key = link_key(url)
        with self._lock:
            existing = self._links.get(key)
            if existing is not None:
                if existing.status == LinkStatus.FAILED:
                    existing.status, existing.error, existing.started_at = LinkStatus.PENDING, "", None
                    self._pending.append(key)
                    self._dispatch_locked()
                    relaunched = True
                else:
                    relaunched = False
                created = False
            else:
                self._links[key] = LinkItem(url=url, video_id=key, is_playlist=is_playlist_url(url))
                self._pending.append(key)
                self._dispatch_locked()
                created, relaunched = True, True
        if relaunched:
            self.updated.emit()                 # hors verrou
        return key, created

    def add(self, url: str) -> Optional[str]:
        key, created = self.add_ex(url)
        return key if created else None

    def get(self, key: str) -> Optional[LinkItem]:
        with self._lock:
            return self._links.get(key)

    def remove(self, key: str):
        with self._lock:
            self._links.pop(key, None)
        self.updated.emit()

    def remove_many(self, keys):
        with self._lock:
            for k in keys:
                self._links.pop(k, None)
        self.updated.emit()

    def set_selected(self, key: str, value: bool):
        with self._lock:
            if key in self._links:
                self._links[key].selected = value

    def retry(self, key: str):
        with self._lock:
            item = self._links.get(key)
            if item and item.status == LinkStatus.FAILED:
                item.status, item.error, item.started_at = LinkStatus.PENDING, "", None
                self._pending.append(key)
            self._dispatch_locked()
        self.updated.emit()

    def retry_all_failed(self):
        with self._lock:
            for key, item in self._links.items():
                if item.status == LinkStatus.FAILED:
                    item.status, item.error, item.started_at = LinkStatus.PENDING, "", None
                    self._pending.append(key)
            self._dispatch_locked()
        self.updated.emit()

    def get_all(self) -> List[LinkItem]:
        with self._lock:
            return list(self._links.values())

    def get_available(self) -> List[LinkItem]:
        with self._lock:
            return [v for v in self._links.values() if v.status == LinkStatus.AVAILABLE]

    def counts(self) -> dict:
        with self._lock:
            vals = list(self._links.values())
        return {
            "pending": sum(1 for v in vals if v.status in (LinkStatus.PENDING, LinkStatus.PROCESSING)),
            "available": sum(1 for v in vals if v.status == LinkStatus.AVAILABLE),
            "failed": sum(1 for v in vals if v.status == LinkStatus.FAILED),
            "total": len(vals),
        }

    def clear_all(self):
        with self._lock:
            self._links.clear()
            self._pending.clear()
            self._active.clear()
        self.updated.emit()


link_queue = LinkQueue()
