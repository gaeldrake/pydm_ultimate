"""
PyDM Ultimate v4.2 — Moteurs FTP (aioftp) et SFTP (paramiko)

  • reprise (REST / seek) après pause ou coupure
  • fichier écrit en .pydm-part puis remplacé atomiquement, jamais d'écrasement
  • chemins et identifiants décodés (%20, %40…)
  • timeouts réseau, retry avec backoff
  • SFTP : vérification de clé d'hôte (TOFU, refus si la clé change)
"""

import asyncio
import logging
import os
import threading
import time
from datetime import datetime
from typing import Callable, Dict, Optional
from urllib.parse import unquote, urlsplit

import aioftp
import paramiko

from constants import KNOWN_HOSTS
from engines.common import SpeedMeter, Throttle
from models import DownloadItem, DownloadStatus
from utils import claim_unique_path, classify_error, free_space

logger = logging.getLogger("PyDM_Ultimate")
CHUNK = 256 * 1024


class _Stopped(Exception):
    pass


def part_path(item: DownloadItem) -> str:
    """Fichier partiel propre à CE téléchargement (pas de collision de noms)."""
    return f"{item.save_path}.{item.id}.pydm-part"


def _parse(item: DownloadItem, default_port: int):
    p = urlsplit(item.url)
    host = p.hostname or ""
    port = p.port or (item.ftp_port if item.ftp_port and item.ftp_port != 21 else default_port)
    user = item.ftp_username or unquote(p.username or "")
    pw = item.ftp_password or unquote(p.password or "")
    if not user and default_port == 21:
        user, pw = "anonymous", pw or "anonymous@"
    return host, port, user, pw, unquote(p.path) or "/"


class FTPEngine:
    def __init__(self, config, throttle: Throttle = None):
        self.config = config
        self.throttle = throttle or Throttle(config)
        self._callbacks: Dict[str, Callable] = {}
        self._reasons: Dict[str, str] = {}               # did -> pause | cancel
        self._tasks: Dict[str, tuple] = {}               # did -> (loop, task)
        self._lock = threading.Lock()

    # ── Callbacks / contrôle ─────────────────────────────────────

    def set_callback(self, event: str, cb: Callable):
        self._callbacks[event] = cb

    def _emit(self, event: str, *args):
        cb = self._callbacks.get(event)
        if cb:
            try:
                cb(*args)
            except Exception as e:                       # pragma: no cover
                logger.error(f"FTP callback erreur ({event}): {e}")

    def reset(self, did: str):
        with self._lock:
            self._reasons.pop(did, None)

    def stop(self, did: str, reason: str):
        with self._lock:
            self._reasons[did] = reason
            entry = self._tasks.get(did)
        if entry and entry[0] is not None:
            loop, task = entry
            loop.call_soon_threadsafe(task.cancel)

    def pause(self, did: str):
        self.stop(did, "pause")

    def cancel(self, did: str):
        self.stop(did, "cancel")

    def is_running(self, did: str) -> bool:
        return did in self._tasks

    def _reason(self, did) -> Optional[str]:
        return self._reasons.get(did)

    def _set_status(self, item, status):
        item.status = status
        self._emit("status_change", item.id, status)

    # ── Fin de transfert commune ─────────────────────────────────

    def _end(self, item: DownloadItem, part: str, reason: Optional[str], exc: Optional[BaseException]):
        item.speed, item.eta_seconds = 0.0, 0
        if exc is None and reason is None:
            return
        if reason == "cancel":
            try:
                os.remove(part)
            except OSError:
                pass
            self._set_status(item, DownloadStatus.CANCELLED)
        elif reason == "pause":
            self._set_status(item, DownloadStatus.PAUSED)
        else:
            raw = f"{type(exc).__name__}: {exc}"
            msg, retry = classify_error(raw)
            logger.error(f"FTP {item.filename}: {raw}")
            item.error_message, item.error_retryable = msg, retry
            self._set_status(item, DownloadStatus.FAILED)

    @staticmethod
    def _complete(item: DownloadItem, part: str, total: int):
        size = os.path.getsize(part)
        if total > 0 and size != total:
            raise IOError(f"Incomplet : {size} / {total} octets")
        os.makedirs(os.path.dirname(item.save_path) or ".", exist_ok=True)
        final = claim_unique_path(item.save_path)
        if final != item.save_path:
            item.save_path = final
            item.filename = os.path.basename(final)
        os.replace(part, final)
        item.downloaded_size = item.total_size = size
        item.date_completed = datetime.now().isoformat(timespec="seconds")

    # ── FTP (asyncio) ────────────────────────────────────────────

    async def download_ftp(self, item: DownloadItem):
        did = item.id
        with self._lock:
            self._tasks[did] = (asyncio.get_running_loop(), asyncio.current_task())
        part = part_path(item)
        exc: Optional[BaseException] = None
        try:
            if self._reason(did):
                raise asyncio.CancelledError()
            self._set_status(item, DownloadStatus.DOWNLOADING)
            item.error_message, item.error_retryable = "", False
            os.makedirs(os.path.dirname(part) or ".", exist_ok=True)
            await self._ftp_transfer(item, part)
            self._complete(item, part, item.total_size)
            self._set_status(item, DownloadStatus.COMPLETED)
            self._emit("download_completed", did)
            return
        except asyncio.CancelledError as e:
            exc = e
        except Exception as e:
            exc = e
        finally:
            reason = self._reason(did)
            with self._lock:
                self._tasks.pop(did, None)
                self._reasons.pop(did, None)
        self._end(item, part, reason or ("pause" if isinstance(exc, asyncio.CancelledError) else None), exc)

    async def _ftp_transfer(self, item: DownloadItem, part: str):
        host, port, user, pw, path = _parse(item, 21)
        timeout = self.config.get("connection_timeout", 30)
        attempts = max(1, int(self.config.get("retry_attempts", 5) or 1))
        attempt = 0
        meter = SpeedMeter()
        while True:
            try:
                async with aioftp.Client.context(
                        host, port, user or "anonymous", pw,
                        socket_timeout=timeout, path_timeout=timeout) as client:
                    size = 0
                    try:
                        st = await client.stat(path)
                        size = int(st.get("size", 0) or 0)
                    except Exception:
                        pass
                    item.total_size = size
                    offset = os.path.getsize(part) if os.path.exists(part) else 0
                    if size and offset > size:
                        offset = 0
                    if size and free_space(os.path.dirname(part)) < size - offset:
                        raise OSError("Espace disque insuffisant")
                    if size and offset == size:
                        return
                    try:
                        await self._ftp_read(client, item, part, path, offset, size, meter)
                    except aioftp.StatusCodeError as e:
                        # serveur sans REST : on repart de zéro
                        if offset and ("REST" in str(e).upper() or "502" in str(e)):
                            await self._ftp_read(client, item, part, path, 0, size, meter)
                        else:
                            raise
                return
            except asyncio.CancelledError:
                raise
            except Exception as e:
                attempt += 1
                raw = f"{type(e).__name__}: {e}"
                if attempt >= attempts or not classify_error(raw)[1]:
                    raise
                await asyncio.sleep(min(10.0, 0.5 * 2 ** attempt))

    async def _ftp_read(self, client, item, part, path, offset, size, meter):
        mode = "ab" if offset else "wb"
        got = offset
        last = 0.0
        async with client.download_stream(path, offset=offset) as stream:
            with open(part, mode) as f:
                async for block in stream.iter_by_block(CHUNK):
                    f.write(block)
                    got += len(block)
                    await self.throttle.wait(len(block))
                    now = time.monotonic()
                    if now - last >= 0.25:
                        last = now
                        speed = meter.update(got)
                        eta = int((size - got) / speed) if speed > 0 and size > got else 0
                        item.downloaded_size, item.speed, item.eta_seconds = got, speed, eta
                        self._emit("progress_update", item.id, got, speed, eta)
        item.downloaded_size = got
        if not size:
            item.total_size = got

    # ── SFTP (thread bloquant) ───────────────────────────────────

    def download_sftp(self, item: DownloadItem):
        did = item.id
        with self._lock:
            self._tasks[did] = (None, None)
        part = part_path(item)
        exc: Optional[BaseException] = None
        try:
            if self._reason(did):
                raise _Stopped()
            self._set_status(item, DownloadStatus.DOWNLOADING)
            item.error_message, item.error_retryable = "", False
            os.makedirs(os.path.dirname(part) or ".", exist_ok=True)
            self._sftp_transfer(item, part)
            self._complete(item, part, item.total_size)
            self._set_status(item, DownloadStatus.COMPLETED)
            self._emit("download_completed", did)
            return
        except _Stopped as e:
            exc = e
        except Exception as e:
            exc = e
        finally:
            reason = self._reason(did)
            with self._lock:
                self._tasks.pop(did, None)
                self._reasons.pop(did, None)
        self._end(item, part, reason, exc)

    def _sftp_transfer(self, item: DownloadItem, part: str):
        host, port, user, pw, path = _parse(item, 22)
        timeout = self.config.get("connection_timeout", 30)
        attempts = max(1, int(self.config.get("retry_attempts", 5) or 1))
        attempt = 0
        meter = SpeedMeter()
        while True:
            client = paramiko.SSHClient()
            try:
                if KNOWN_HOSTS.exists():
                    client.load_host_keys(str(KNOWN_HOSTS))
                client.set_missing_host_key_policy(_TOFUPolicy())
                client.connect(host, port=port, username=user or None, password=pw or None,
                               timeout=timeout, banner_timeout=timeout, auth_timeout=timeout,
                               allow_agent=not pw, look_for_keys=not pw)
                sftp = client.open_sftp()
                sftp.get_channel().settimeout(timeout)
                size = int(sftp.stat(path).st_size or 0)
                item.total_size = size
                offset = os.path.getsize(part) if os.path.exists(part) else 0
                if size and offset > size:
                    offset = 0
                if size and free_space(os.path.dirname(part)) < size - offset:
                    raise OSError("Espace disque insuffisant")
                got, last = offset, 0.0
                if not (size and offset == size):
                    with sftp.open(path, "rb") as rf, open(part, "ab" if offset else "wb") as wf:
                        rf.prefetch()
                        if offset:
                            rf.seek(offset)
                        while True:
                            if self._reason(item.id):
                                raise _Stopped()
                            data = rf.read(CHUNK)
                            if not data:
                                break
                            wf.write(data)
                            got += len(data)
                            self.throttle.wait_sync(len(data))
                            now = time.monotonic()
                            if now - last >= 0.25:
                                last = now
                                speed = meter.update(got)
                                eta = int((size - got) / speed) if speed > 0 and size > got else 0
                                item.downloaded_size, item.speed, item.eta_seconds = got, speed, eta
                                self._emit("progress_update", item.id, got, speed, eta)
                item.downloaded_size = got
                if not size:
                    item.total_size = got
                return
            except _Stopped:
                raise
            except Exception as e:
                attempt += 1
                raw = f"{type(e).__name__}: {e}"
                if attempt >= attempts or not classify_error(raw)[1] or self._reason(item.id):
                    raise
                time.sleep(min(10.0, 0.5 * 2 ** attempt))
            finally:
                try:
                    client.close()
                except Exception:
                    pass


class _TOFUPolicy(paramiko.MissingHostKeyPolicy):
    """Trust-On-First-Use : mémorise la clé la 1ʳᵉ fois ; si elle change
    ensuite, paramiko lève BadHostKeyException et la connexion est refusée."""
    def missing_host_key(self, client, hostname, key):
        client.get_host_keys().add(hostname, key.get_name(), key)
        try:
            client.save_host_keys(str(KNOWN_HOSTS))
        except Exception as e:                           # pragma: no cover
            logger.warning(f"known_hosts non écrit: {e}")
