"""
PyDM Ultimate v4.2 — Gestionnaire central de téléchargements

  • UNE file d'attente pour HTTP / FTP / SFTP / vidéo (YouTube, réseaux sociaux)
  • UN seul mécanisme de retry (backoff exponentiel, erreurs réessayables seulement)
  • pause / reprise / annulation fiables (jamais de coroutine zombie)
  • historique SQLite, persistance différée (pas d'écriture disque à chaque tick)
  • arrêt idempotent
"""

import asyncio
import csv
import logging
import os
import shutil
import threading
import time
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit, urlunsplit

from PySide6.QtCore import QObject, Signal

from config import ConfigManager, DownloadDatabase
from constants import TEMP_DIR, quality_key
from engines.common import Throttle
from engines.ftp_engine import FTPEngine, part_path
from engines.http_engine import HTTPDownloadEngine
from engines.video_engine import VideoEngine
from models import DownloadItem, DownloadStatus, DownloadType
from utils import (
    category_dir, clean_filename, csv_safe, detect_category, detect_filename,
    detect_platform, is_valid_url,
)

logger = logging.getLogger("PyDM_Ultimate")

_VIDEO_PLATFORMS = ("youtube", "facebook", "pinterest", "instagram", "tiktok")
_TERMINAL = (DownloadStatus.COMPLETED, DownloadStatus.CANCELLED)
# Nom provisoire d'une vidéo dont les métadonnées ne sont pas encore connues.
PLACEHOLDER_FILENAME = "(analyse en cours…)"


class DownloadManager(QObject):
    # Émis depuis n'importe quel thread ; Qt met en file vers le thread UI.
    ui_event = Signal(str, object)

    def __init__(self, config: ConfigManager, parent=None):
        super().__init__(parent)
        self.config = config
        self.db = DownloadDatabase()
        self.throttle = Throttle(config)
        self.http_engine = HTTPDownloadEngine(config, self.throttle)
        self.ftp_engine = FTPEngine(config, self.throttle)
        self.video_engine = VideoEngine(config)

        self._lock = threading.RLock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._executor = ThreadPoolExecutor(max_workers=12, thread_name_prefix="pydm-dl")
        self._futures: Dict[str, object] = {}
        self._retry_counts: Dict[str, int] = {}
        self._retry_timers: Dict[str, threading.Timer] = {}
        self._running = True
        self._dirty = False
        self._closed = False
        self._wake = threading.Event()

        self._start_loop()
        for engine in (self.http_engine, self.ftp_engine, self.video_engine):
            engine.set_callback("progress_update", self._on_progress)
            engine.set_callback("status_change", self._on_status_change)
            engine.set_callback("download_completed", self._on_completed)

        self.downloads: List[DownloadItem] = self.db.load_downloads()
        self.history: List[dict] = self.db.load_history()
        self._thread = threading.Thread(target=self._scheduler_loop, daemon=True,
                                        name="DownloadScheduler")
        self._thread.start()

    # ── Boucle asyncio ───────────────────────────────────────────

    def _start_loop(self):
        started = threading.Event()

        def run():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            started.set()
            self._loop.run_forever()

        threading.Thread(target=run, daemon=True, name="AsyncLoop").start()
        if not started.wait(5.0) or self._loop is None:
            raise RuntimeError("La boucle asynchrone n'a pas démarré")

    def _engine_for(self, item: DownloadItem):
        if item.download_type == DownloadType.VIDEO:
            return self.video_engine
        if item.download_type in (DownloadType.FTP, DownloadType.SFTP):
            return self.ftp_engine
        return self.http_engine

    def _notify_ui(self, event: str, data=None):
        try:
            self.ui_event.emit(event, data)
        except RuntimeError:           # QObject déjà détruit à la fermeture
            pass

    # ── Callbacks moteurs (threads quelconques) ──────────────────

    def _on_progress(self, did, downloaded, speed, eta):
        item = self.get_download(did)
        if item:
            item.downloaded_size, item.speed, item.eta_seconds = downloaded, speed, eta
            self._notify_ui("progress", did)

    def _on_status_change(self, did, status):
        item = self.get_download(did)
        if not item:
            return
        item.status = status
        self._dirty = True
        if status == DownloadStatus.FAILED and item.filename == PLACEHOLDER_FILENAME:
            # Ne jamais laisser « (analyse en cours…) » comme nom définitif.
            item.filename = detect_filename(item.url)
            if item.save_path and os.path.basename(item.save_path) == PLACEHOLDER_FILENAME:
                item.save_path = os.path.join(os.path.dirname(item.save_path), item.filename)
        self._notify_ui("status", did)
        if status == DownloadStatus.FAILED:
            if item.options.pop("_html_page", None) and not item.options.get("_video_tried"):
                self._switch_to_video(item)
            else:
                self._maybe_schedule_retry(item)
        elif status in (DownloadStatus.COMPLETED, DownloadStatus.PAUSED,
                        DownloadStatus.CANCELLED):
            self._wake.set()

    def _on_completed(self, did):
        item = self.get_download(did)
        if not item:
            return
        # Le moteur signale la fin AVANT que son futur ne soit résolu. On retire
        # donc le futur ici, AVANT de publier COMPLETED : sinon l'UI (et les
        # tests) peuvent voir un téléchargement « terminé » alors que le
        # gestionnaire le croit encore en cours (échec intermittent ~1/15).
        with self._lock:
            self._futures.pop(did, None)
        item.status = DownloadStatus.COMPLETED
        entry = {
            "timestamp": datetime.now().isoformat(timespec="microseconds"),
            "filename": item.filename, "url": item.url, "size": int(item.total_size or 0),
            "date": item.date_completed, "path": item.save_path,
            "category": item.category, "type": item.download_type.name,
            "platform": item.platform, "status": "completed",
        }
        with self._lock:
            self.history.insert(0, entry)
            del self.history[2000:]
            self._retry_counts.pop(did, None)
            timer = self._retry_timers.pop(did, None)
        if timer:
            timer.cancel()
        try:
            self.db.append_history(entry)
        except Exception as e:
            logger.error(f"Historique non enregistré: {e}")
        self.save_state(now=True)
        self._notify_ui("completed", did)
        self._wake.set()

    def _switch_to_video(self, item: DownloadItem):
        """L'URL est une page web (Vimeo, X, Dailymotion…) → on tente yt-dlp."""
        with self._lock:
            item.options["_video_tried"] = True
            item.download_type = DownloadType.VIDEO
            item.save_dir = item.save_dir or os.path.dirname(item.save_path) \
                or self.config.get("download_directory")
            item.filename = PLACEHOLDER_FILENAME
            item.filename_auto = False
            item.error_message = ""
            item.status = DownloadStatus.QUEUED
        self._notify_ui("status", item.id)
        self._wake.set()

    # ── Retry automatique (unique) ───────────────────────────────

    def _maybe_schedule_retry(self, item: DownloadItem):
        if not (self.config.get("auto_retry_failed", True) and item.error_retryable):
            return
        with self._lock:
            if item.id in self._retry_timers:
                return
            count = self._retry_counts.get(item.id, 0)
            if count >= int(self.config.get("auto_retry_max", 3)):
                return
            self._retry_counts[item.id] = count + 1
            delay = min(600, int(self.config.get("auto_retry_delay", 30)) * (2 ** count))
            item.next_retry_at = time.time() + delay
            timer = threading.Timer(delay, self._auto_retry, args=[item.id])
            timer.daemon = True
            self._retry_timers[item.id] = timer
        timer.start()
        logger.info(f"Retry {count + 1} de {item.filename} dans {delay}s")
        self._notify_ui("status", item.id)

    def _auto_retry(self, did: str):
        with self._lock:
            self._retry_timers.pop(did, None)
            item = next((d for d in self.downloads if d.id == did), None)
            if not item or item.status != DownloadStatus.FAILED:
                return
            item.status = DownloadStatus.QUEUED
            item.next_retry_at = 0.0
        self._dirty = True
        self._notify_ui("status", did)
        self._process_queue()

    def _cancel_retry(self, did: str):
        with self._lock:
            timer = self._retry_timers.pop(did, None)
        if timer:
            timer.cancel()

    # ── API publique : lecture ───────────────────────────────────

    def get_download(self, did: str) -> Optional[DownloadItem]:
        with self._lock:
            return next((d for d in self.downloads if d.id == did), None)

    def find_duplicate(self, url: str, extract_audio=None, quality=None) -> Optional[DownloadItem]:
        with self._lock:
            for d in self.downloads:
                if d.url == url and d.status not in _TERMINAL:
                    if d.download_type == DownloadType.VIDEO:
                        if extract_audio is not None and d.video_extract_audio != bool(extract_audio):
                            continue
                        # « 1080p » et « 1080p (Full HD) » sont la MÊME qualité :
                        # on compare la hauteur cible, jamais le libellé.
                        if quality is not None and quality_key(d.video_quality) != quality_key(quality):
                            continue
                    return d
        return None

    # ── API publique : ajout ─────────────────────────────────────

    def add_download(self, *args, **kwargs) -> DownloadItem:
        return self.add_download_ex(*args, **kwargs)[0]

    def add_download_ex(
        self, url: str, save_path: str = "", filename: str = "",
        quality: str = None, extract_audio: bool = None,
        num_segments: int = None, headers: dict = None,
        ftp_user: str = "", ftp_pass: str = "", start_immediately: bool = True,
        options: dict = None, is_playlist: bool = False, playlist_items: str = "",
        save_dir: str = "", notes: str = "", force_video: bool = False,
    ) -> Tuple[DownloadItem, bool]:
        """Retourne (item, créé). Si l'URL est déjà en cours → (existant, False)."""
        url = (url or "").strip()
        if not is_valid_url(url):
            raise ValueError("URL invalide")
        if quality is None:
            quality = self.config.get("video_default_quality", "best")
        if extract_audio is None:
            extract_audio = bool(self.config.get("video_extract_audio", False))

        dup = self.find_duplicate(url, extract_audio, quality)
        if dup is not None:
            if dup.status in (DownloadStatus.FAILED, DownloadStatus.PAUSED):
                self.resume_download(dup.id)
            self._notify_ui("duplicate", dup.id)
            return dup, False

        parts = urlsplit(url)
        headers = dict(headers or {})
        low = parts.scheme.lower()
        if low == "ftp":
            dl_type = DownloadType.FTP
        elif low == "sftp":
            dl_type = DownloadType.SFTP
        elif force_video or detect_platform(url) in _VIDEO_PLATFORMS:
            dl_type = DownloadType.VIDEO
        else:
            dl_type = DownloadType.HTTP

        # Identifiants dans l'URL → champs séparés (jamais stockés en clair dans l'URL)
        if parts.username and dl_type != DownloadType.VIDEO:
            user, pw = unquote(parts.username), unquote(parts.password or "")
            host = parts.hostname + (f":{parts.port}" if parts.port else "")
            url = urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))
            if dl_type == DownloadType.HTTP:
                headers.setdefault("Authorization",
                                   "Basic " + b64encode(f"{user}:{pw}".encode()).decode())
            else:
                ftp_user, ftp_pass = ftp_user or user, ftp_pass or pw

        base_dir = self.config.get("download_directory")
        auto_cat = bool(self.config.get("auto_categorize"))
        filename_auto = False
        if save_path and os.path.isdir(save_path):
            save_dir, save_path = save_path, ""

        if dl_type == DownloadType.VIDEO:
            category = "Music" if extract_audio else "Video"
            if not save_dir:
                save_dir = category_dir(base_dir, category) if auto_cat else base_dir
            filename = clean_filename(filename, "") or PLACEHOLDER_FILENAME
            full = os.path.join(save_dir, filename)
        else:
            if filename:
                filename = clean_filename(filename)
            else:
                filename, filename_auto = detect_filename(url), True
            category = detect_category(filename)
            if save_path:
                full = save_path
                save_dir = os.path.dirname(save_path)
            else:
                if not save_dir:
                    save_dir = category_dir(base_dir, category) if auto_cat else base_dir
                full = os.path.join(save_dir, filename)

        opts = dict(options or {})
        if auto_cat and filename_auto and not save_path and dl_type != DownloadType.VIDEO:
            opts["category_base"] = base_dir     # le moteur reclasse après lecture du nom réel

        item = DownloadItem(
            url=url, filename=filename, save_path=full,
            save_dir=save_dir if dl_type == DownloadType.VIDEO else "",
            download_type=dl_type, category=category, platform=detect_platform(url),
            num_segments=int(num_segments or self.config.get("default_segments", 8)),
            video_quality=quality, video_extract_audio=bool(extract_audio),
            headers=headers, ftp_username=ftp_user, ftp_password=ftp_pass,
            filename_auto=filename_auto, options=opts, is_playlist=bool(is_playlist),
            playlist_items=playlist_items or "", notes=notes,
            status=DownloadStatus.QUEUED if start_immediately else DownloadStatus.PAUSED,
        )
        with self._lock:
            self.downloads.append(item)
        self.save_state(now=True)
        self._notify_ui("added", item.id)
        if start_immediately:
            self._process_queue()
        return item, True

    # ── File d'attente ───────────────────────────────────────────

    def _process_queue(self):
        max_conc = max(1, int(self.config.get("max_concurrent_downloads", 3)))
        with self._lock:
            if self._closed:
                return
            active = sum(1 for d in self.downloads if d.is_active)
            free = max_conc - active
            if free <= 0:
                return
            queued = [d for d in self.downloads if d.status == DownloadStatus.QUEUED
                      and not self._busy(d.id)]
            queued.sort(key=lambda d: d.date_added)
            for item in queued[:free]:
                self._start_download(item)

    def _busy(self, did: str) -> bool:
        f = self._futures.get(did)
        return f is not None and not f.done()

    def _start_download(self, item: DownloadItem):
        """Appelé sous self._lock."""
        engine = self._engine_for(item)
        engine.reset(item.id)
        item.status = (DownloadStatus.EXTRACTING if item.download_type == DownloadType.VIDEO
                       else DownloadStatus.DOWNLOADING)
        item.error_message, item.error_retryable, item.next_retry_at = "", False, 0.0
        try:
            if item.download_type == DownloadType.VIDEO:
                fut = self._executor.submit(engine.download, item)
            elif item.download_type == DownloadType.FTP:
                fut = asyncio.run_coroutine_threadsafe(engine.download_ftp(item), self._loop)
            elif item.download_type == DownloadType.SFTP:
                fut = self._executor.submit(engine.download_sftp, item)
            else:
                fut = asyncio.run_coroutine_threadsafe(engine.execute_download(item), self._loop)
        except Exception as e:
            logger.error(f"Démarrage impossible {item.id}: {e}")
            item.status, item.error_message = DownloadStatus.FAILED, str(e)
            self._notify_ui("status", item.id)
            return
        self._futures[item.id] = fut
        fut.add_done_callback(lambda f, did=item.id: self._on_future_done(did, f))
        self._dirty = True
        self._notify_ui("status", item.id)

    def _on_future_done(self, did: str, fut):
        with self._lock:
            current = self._futures.get(did) is fut
            if current:
                self._futures.pop(did, None)
        if current:                       # un ancien callback ne doit pas toucher un nouveau run
            try:
                exc = fut.exception()
            except Exception:
                exc = None
            item = self.get_download(did)
            if item and exc and item.status not in _TERMINAL:
                logger.error(f"Erreur inattendue {did}: {exc!r}")
                item.error_message, item.error_retryable = f"Erreur interne : {exc}", False
                item.status = DownloadStatus.FAILED
                self._notify_ui("status", did)
            elif item and item.is_active:         # un moteur n'a pas posé de statut final
                item.status = DownloadStatus.FAILED
                item.error_message = item.error_message or "Interrompu"
                self._notify_ui("status", did)
        self._wake.set()

    # ── Contrôles ────────────────────────────────────────────────

    def pause_download(self, did: str):
        item = self.get_download(did)
        if not item:
            return
        self._cancel_retry(did)
        if item.is_active:
            self._engine_for(item).pause(did)
        elif item.status not in (DownloadStatus.QUEUED, DownloadStatus.FAILED):
            return
        item.status = DownloadStatus.PAUSED
        item.speed, item.eta_seconds, item.next_retry_at = 0.0, 0, 0.0
        self._dirty = True
        self._notify_ui("status", did)

    def resume_download(self, did: str):
        item = self.get_download(did)
        if item and item.status in (DownloadStatus.PAUSED, DownloadStatus.FAILED):
            self._cancel_retry(did)
            self._retry_counts.pop(did, None)
            item.status = DownloadStatus.QUEUED
            item.error_message, item.error_retryable, item.next_retry_at = "", False, 0.0
            self._dirty = True
            self._notify_ui("status", did)
            self._process_queue()

    def retry_download(self, did: str):
        self.resume_download(did)

    def retry_failed(self):
        with self._lock:
            ids = [d.id for d in self.downloads if d.status == DownloadStatus.FAILED]
        for did in ids:
            self.resume_download(did)

    def cancel_download(self, did: str):
        self.remove_download(did)

    def remove_download(self, did: str, delete_file: bool = False):
        item = self.get_download(did)
        if not item:
            return
        self._cancel_retry(did)
        engine = self._engine_for(item)
        if item.is_active or self._busy(did):
            engine.cancel(did)
        with self._lock:
            self.downloads = [d for d in self.downloads if d.id != did]
            self._retry_counts.pop(did, None)
        self._cleanup_item_files(item, delete_final=delete_file)
        self.save_state(now=True)
        self._notify_ui("removed", did)
        self._wake.set()

    def _cleanup_item_files(self, item: DownloadItem, delete_final: bool):
        """Supprime les fichiers partiels de CET item (jamais ceux des autres)."""
        shutil.rmtree(os.path.join(str(TEMP_DIR), item.id), ignore_errors=True)
        if item.status != DownloadStatus.COMPLETED:
            if item.download_type in (DownloadType.FTP, DownloadType.SFTP) and item.save_path:
                try:
                    os.remove(part_path(item))
                except OSError:
                    pass
            elif item.download_type == DownloadType.VIDEO:
                VideoEngine._cleanup(item.options.get("_files", []))
        elif delete_final and item.save_path and os.path.isfile(item.save_path):
            try:
                os.remove(item.save_path)
            except OSError as e:
                logger.warning(f"Suppression impossible {item.save_path}: {e}")

    def pause_all(self):
        with self._lock:
            ids = [d.id for d in self.downloads
                   if d.is_active or d.status == DownloadStatus.QUEUED]
        for did in ids:
            self.pause_download(did)

    def resume_all(self):
        with self._lock:
            ids = [d.id for d in self.downloads if d.status == DownloadStatus.PAUSED]
        for did in ids:
            self.resume_download(did)

    def clear_completed(self):
        with self._lock:
            self.downloads = [d for d in self.downloads
                              if d.status not in (DownloadStatus.COMPLETED, DownloadStatus.CANCELLED)]
        self.save_state(now=True)
        self._notify_ui("refresh", None)

    def clear_history(self):
        with self._lock:
            self.history = []
        self.db.clear_history()
        self._notify_ui("refresh", None)

    def delete_history_entry(self, entry: dict):
        with self._lock:
            self.history = [h for h in self.history
                            if not (h.get("url") == entry.get("url")
                                    and h.get("timestamp") == entry.get("timestamp"))]
        self.db.delete_history(entry.get("url", ""), entry.get("timestamp", ""),
                               entry_id=entry.get("id"))
        self._notify_ui("refresh", None)

    # ── Historique : lecture indexée (UI / export) ───────────────

    def search_history(self, limit: int = 500, offset: int = 0, **filters) -> List[dict]:
        """Recherche SQL paginée. Remplace le scan Python de HistoryPage."""
        try:
            return self.db.search_history(limit=limit, offset=offset, **filters)
        except Exception as e:                       # DB fermée / verrouillée
            logger.error(f"Recherche historique impossible: {e}")
            return []

    def history_count(self, **filters) -> int:
        try:
            return self.db.count_history(**filters)
        except Exception as e:
            logger.error(f"Comptage historique impossible: {e}")
            return 0

    def history_stats(self) -> dict:
        try:
            return self.db.history_stats()
        except Exception:
            return {"total": 0, "completed": 0, "failed": 0, "bytes": 0}

    # ── Persistance ──────────────────────────────────────────────

    def save_state(self, now: bool = False):
        if not now:
            self._dirty = True
            return
        with self._lock:
            snapshot = list(self.downloads)
            self._dirty = False
        self.db.save_downloads(snapshot)

    # ── Statistiques / export ────────────────────────────────────

    def get_statistics(self) -> dict:
        with self._lock:
            downloads = list(self.downloads)
        active = [d for d in downloads if d.is_active]
        return {
            "total": len(downloads),
            "active": len(active),
            "completed": sum(1 for d in downloads if d.status == DownloadStatus.COMPLETED),
            "queued": sum(1 for d in downloads if d.status == DownloadStatus.QUEUED),
            "paused": sum(1 for d in downloads if d.status == DownloadStatus.PAUSED),
            "failed": sum(1 for d in downloads if d.status == DownloadStatus.FAILED),
            "total_speed": sum(d.speed for d in active),
            "total_downloaded": sum(d.total_size for d in downloads
                                    if d.status == DownloadStatus.COMPLETED),
            "active_progress": (sum(d.progress for d in active) / len(active)) if active else 0,
        }

    def export_history_csv(self, filepath: str) -> bool:
        """Exporte TOUT l'historique (base SQLite), pas seulement le cache.

        Les cellules sont neutralisées contre l'injection de formules Excel.
        """
        cols = ["timestamp", "filename", "url", "size", "date", "path",
                "category", "type", "platform", "status"]
        try:
            with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                for row in self.db.iter_history():
                    w.writerow({k: csv_safe(row.get(k)) for k in cols})
            return True
        except Exception as e:
            logger.error(f"Export CSV erreur: {e}")
            # Repli : au moins le cache mémoire (jamais d'échec silencieux).
            try:
                with self._lock:
                    rows = list(self.history)
                if not rows:
                    return False
                with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                    w.writeheader()
                    w.writerows({k: csv_safe(r.get(k)) for k in cols} for r in rows)
                return True
            except Exception as e2:
                logger.error(f"Export CSV (repli) erreur: {e2}")
                return False

    # ── Scheduler ────────────────────────────────────────────────

    def _scheduler_loop(self):
        last_save = 0.0
        while self._running:
            self._wake.wait(1.0)
            self._wake.clear()
            try:
                self._process_queue()
                if self._dirty and time.time() - last_save > 2.0:
                    last_save = time.time()
                    self.save_state(now=True)
            except Exception as e:
                logger.error(f"Scheduler erreur: {e}")

    # ── Arrêt (idempotent) ───────────────────────────────────────

    def shutdown(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._running = False
        self._wake.set()
        with self._lock:
            actives = [d for d in self.downloads if d.is_active]
            timers = list(self._retry_timers.values())
            self._retry_timers.clear()
        for t in timers:
            t.cancel()
        for d in actives:
            self._engine_for(d).pause(d.id)
        deadline = time.time() + 4.0
        while time.time() < deadline and any(self._busy(d.id) for d in actives):
            time.sleep(0.05)
        for d in actives:
            if d.is_active:
                d.status = DownloadStatus.PAUSED
        self.save_state(now=True)
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.db.close()
