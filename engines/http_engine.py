"""
PyDM Ultimate v4.2 — Moteur HTTP multi-segments

Garanties :
  • sonde fiable (HEAD, puis GET Range 0-0 si HEAD refusé / incomplet)
  • chaque réponse est contrôlée (206 attendu, Content-Range vérifié) ;
    si le serveur ignore Range → bascule automatique en flux unique
  • reprise exacte après pause / redémarrage / coupure réseau (par segment)
  • pause = connexions fermées, fichiers temporaires conservés (pas de zombie)
  • limite de débit GLOBALE (tous segments, tous téléchargements)
  • jamais d'écrasement : « nom (1).ext » si le fichier existe
  • taille finale vérifiée avant de déclarer « Terminé »
"""

import asyncio
import json
import logging
import os
import re
import shutil
import time
from collections import deque
from datetime import datetime
from typing import Callable, Dict, List, Optional
from urllib.parse import urlsplit, urlunsplit, unquote

import aiohttp

from constants import TEMP_DIR
from engines.common import Throttle
from models import DownloadItem, DownloadStatus, SegmentInfo
from utils import (
    category_dir, classify_error, detect_category, detect_filename, free_space,
    is_retryable, claim_unique_path,
)

logger = logging.getLogger("PyDM_Ultimate")

CHUNK = 256 * 1024
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


class RangeUnsupported(Exception):
    """Le serveur n'honore pas l'en-tête Range."""


class NotDirectFile(Exception):
    """L'URL renvoie une page web (text/html), pas un fichier à télécharger."""


class HTTPStatusError(Exception):
    def __init__(self, status: int):
        super().__init__(f"HTTP {status}")
        self.status = status


class _Ctl:
    """État de contrôle d'un téléchargement en cours."""
    def __init__(self):
        self.reason: Optional[str] = None        # None | "pause" | "cancel"
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.main_task: Optional[asyncio.Task] = None


class HTTPDownloadEngine:
    def __init__(self, config, throttle: Throttle = None):
        self.config = config
        self._ctl: Dict[str, _Ctl] = {}
        self._pre: Dict[str, str] = {}          # ordre d'arrêt reçu avant le démarrage
        self._callbacks: Dict[str, Callable] = {}
        self.throttle = throttle or Throttle(config)   # limiteur de débit global

    # ── Callbacks ────────────────────────────────────────────────

    def set_callback(self, event: str, cb: Callable):
        self._callbacks[event] = cb

    def _emit(self, event: str, *args):
        cb = self._callbacks.get(event)
        if cb:
            try:
                cb(*args)
            except Exception as e:                       # pragma: no cover
                logger.error(f"HTTP callback erreur ({event}): {e}")

    # ── Contrôle (appelable depuis n'importe quel thread) ────────

    def reset(self, did: str):
        self._pre.pop(did, None)

    def stop(self, did: str, reason: str):
        ctl = self._ctl.get(did)
        if not ctl:
            self._pre[did] = reason
            return
        ctl.reason = reason
        if ctl.loop and ctl.main_task:
            ctl.loop.call_soon_threadsafe(ctl.main_task.cancel)

    def pause(self, did: str):
        self.stop(did, "pause")

    def cancel(self, did: str):
        self.stop(did, "cancel")

    def is_running(self, did: str) -> bool:
        return did in self._ctl

    # ── Limiteur de débit ────────────────────────────────────────

    async def _throttle(self, nbytes: int):
        await self.throttle.wait(nbytes)

    # ── Préparation de la requête ────────────────────────────────

    def _prepare(self, item: DownloadItem):
        url = item.url
        parts = urlsplit(url)
        auth = None
        if parts.username:
            auth = aiohttp.BasicAuth(unquote(parts.username), unquote(parts.password or ""))
            host = parts.hostname + (f":{parts.port}" if parts.port else "")
            url = urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))
        headers = {
            "User-Agent": self.config.get("user_agent"),
            "Accept": "*/*",
            "Accept-Encoding": "identity",      # pas de gzip : Range/longueurs fiables
        }
        for k, v in (item.headers or {}).items():
            if k.lower() not in ("range", "host", "content-length", "accept-encoding"):
                headers[k] = v
        ref = item.options.get("referer") if item.options else None
        if ref:
            headers["Referer"] = ref
        proxy = self.config.get("proxy", "") or None
        if proxy and not proxy.lower().startswith(("http://", "https://")):
            # aiohttp ne gère que les proxies HTTP(S) sans aiohttp_socks.
            if not getattr(self, "_socks_warned", False):
                self._socks_warned = True
                logger.warning("Proxy « %s » ignoré : seuls les proxies HTTP(S) sont "
                               "pris en charge pour HTTP/FTP (aiohttp).", proxy)
            proxy = None
        return url, headers, auth, proxy

    def _session(self, nconn: int) -> aiohttp.ClientSession:
        timeout = aiohttp.ClientTimeout(
            total=None,
            sock_connect=self.config.get("connection_timeout", 30),
            sock_read=60,
        )
        verify = self.config.get("verify_ssl", True)
        connector = aiohttp.TCPConnector(
            ssl=None if verify else False, limit=max(4, nconn + 2))
        return aiohttp.ClientSession(timeout=timeout, connector=connector)

    # ── Sonde ────────────────────────────────────────────────────

    async def _probe(self, session, url, headers, auth, proxy) -> dict:
        info = {"size": 0, "resumable": False, "headers": {}, "url": url}
        head_ok = False
        try:
            async with session.head(url, headers=headers, auth=auth, proxy=proxy,
                                    allow_redirects=True) as r:
                if r.status < 400:
                    head_ok = True
                    h = r.headers
                    info["headers"] = dict(h)
                    info["url"] = str(r.url)
                    info["size"] = int(h.get("Content-Length") or 0)
                    info["resumable"] = (info["size"] > 0
                                         and h.get("Accept-Ranges", "").lower() == "bytes")
                elif r.status in (401, 407):
                    raise HTTPStatusError(r.status)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass                                   # on retente avec GET Range

        if info["resumable"]:
            return info

        # GET Range 0-0 : détecte 206 même sans Accept-Ranges, et donne la taille
        try:
            h2 = dict(headers)
            h2["Range"] = "bytes=0-0"
            async with session.get(url, headers=h2, auth=auth, proxy=proxy,
                                   allow_redirects=True) as r:
                if r.status == 206:
                    m = re.match(r"bytes\s+\d+-\d+/(\d+|\*)", r.headers.get("Content-Range", ""))
                    total = int(m.group(1)) if m and m.group(1) != "*" else 0
                    info.update(size=total or info["size"], resumable=total > 0,
                                headers=dict(r.headers), url=str(r.url))
                elif r.status == 200:
                    info.update(size=int(r.headers.get("Content-Length") or info["size"]),
                                resumable=False, headers=dict(r.headers), url=str(r.url))
                elif r.status == 416:
                    pass                           # fichier vide
                elif not head_ok:
                    raise HTTPStatusError(r.status)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if not head_ok:
                raise
        return info

    # ── Segments ─────────────────────────────────────────────────

    @staticmethod
    def _make_segments(total: int, n: int, tmp: str) -> List[SegmentInfo]:
        if total <= 0 or n <= 1:
            end = total - 1 if total > 0 else -1
            return [SegmentInfo(0, 0, end, temp_file=os.path.join(tmp, "seg_0.part"))]
        size = total // n
        segs = []
        for i in range(n):
            start = i * size
            end = total - 1 if i == n - 1 else start + size - 1
            segs.append(SegmentInfo(i, start, end,
                                    temp_file=os.path.join(tmp, f"seg_{i}.part")))
        return segs

    @staticmethod
    def _restore(segs: List[SegmentInfo], ranged: bool):
        """Reprend là où les fichiers temporaires s'arrêtent."""
        for s in segs:
            have = os.path.getsize(s.temp_file) if os.path.exists(s.temp_file) else 0
            if not ranged:
                have = 0                              # flux non reprenable : repart de zéro
            if s.end_byte >= 0:
                have = min(have, s.total_size)
            s.downloaded = have
            s.completed = s.end_byte >= 0 and have >= s.total_size

    async def _segment(self, session, url, headers, auth, proxy,
                       seg: SegmentInfo, ranged: bool, total: int):
        attempts = max(1, int(self.config.get("retry_attempts", 5) or 1))
        attempt = 0
        while True:
            try:
                await self._fetch(session, url, headers, auth, proxy, seg, ranged, total)
                return
            except (asyncio.CancelledError, RangeUnsupported):
                raise
            except Exception as e:
                attempt += 1
                code = f"{type(e).__name__}: {e}"
                retryable = (isinstance(e, HTTPStatusError) and e.status in RETRY_STATUS) \
                    or is_retryable(code)
                if attempt >= attempts or not retryable:
                    raise
                logger.info(f"Segment {seg.index} : {code} — essai {attempt}/{attempts}")
                await asyncio.sleep(min(10.0, 0.5 * 2 ** attempt))

    async def _fetch(self, session, url, headers, auth, proxy,
                     seg: SegmentInfo, ranged: bool, total: int):
        if seg.end_byte >= 0 and seg.downloaded >= seg.total_size:
            seg.completed = True
            return
        offset = seg.start_byte + seg.downloaded
        hdrs = dict(headers)
        if ranged:
            hdrs["Range"] = f"bytes={offset}-" + (str(seg.end_byte) if seg.end_byte >= 0 else "")
        async with session.get(url, headers=hdrs, auth=auth, proxy=proxy,
                               allow_redirects=True) as resp:
            if resp.status >= 400:
                raise HTTPStatusError(resp.status)
            if ranged:
                if resp.status == 206:
                    m = re.match(r"bytes\s+(\d+)-", resp.headers.get("Content-Range", ""))
                    if m and int(m.group(1)) != offset:
                        raise RangeUnsupported()
                elif resp.status == 200:
                    whole = seg.end_byte < 0 or seg.end_byte + 1 == total
                    if not (offset == 0 and whole):
                        raise RangeUnsupported()
                    seg.downloaded = 0                 # corps complet : on repart de 0
            elif resp.status not in (200, 206):
                raise HTTPStatusError(resp.status)
            elif seg.downloaded:
                seg.downloaded = 0                     # flux non reprenable

            remaining = (seg.total_size - seg.downloaded) if seg.end_byte >= 0 else None
            mode = "ab" if seg.downloaded > 0 else "wb"
            with open(seg.temp_file, mode) as f:
                async for chunk in resp.content.iter_chunked(CHUNK):
                    if remaining is not None:
                        if len(chunk) > remaining:
                            chunk = chunk[:remaining]
                        remaining -= len(chunk)
                    f.write(chunk)
                    seg.downloaded += len(chunk)
                    await self._throttle(len(chunk))
                    if remaining == 0:
                        break
        if seg.end_byte >= 0 and seg.downloaded < seg.total_size:
            raise IOError("Incomplet : connexion fermée avant la fin")
        seg.completed = True

    # ── Progression ──────────────────────────────────────────────

    async def _progress(self, item: DownloadItem, segs: List[SegmentInfo], total: int):
        window = deque(maxlen=12)                      # ~3 s d'historique
        while True:
            await asyncio.sleep(0.25)
            done = sum(s.downloaded for s in segs)
            now = time.monotonic()
            window.append((now, done))
            t0, d0 = window[0]
            speed = (done - d0) / (now - t0) if now > t0 else 0.0
            eta = int((total - done) / speed) if speed > 0 and total > done else 0
            item.downloaded_size = done
            item.speed = speed
            item.eta_seconds = eta
            self._emit("progress_update", item.id, done, speed, eta)

    # ── Point d'entrée ───────────────────────────────────────────

    async def execute_download(self, item: DownloadItem):
        did = item.id
        ctl = _Ctl()
        ctl.loop = asyncio.get_running_loop()
        ctl.main_task = asyncio.current_task()
        ctl.reason = self._pre.pop(did, None)
        self._ctl[did] = ctl
        tmp = os.path.join(str(TEMP_DIR), did)
        try:
            if ctl.reason:
                raise asyncio.CancelledError()
            self._set_status(item, DownloadStatus.DOWNLOADING)
            item.error_message = ""
            item.error_retryable = False
            await self._run(item, tmp)
        except asyncio.CancelledError:
            item.speed, item.eta_seconds = 0.0, 0
            if ctl.reason == "cancel":
                shutil.rmtree(tmp, ignore_errors=True)
                self._set_status(item, DownloadStatus.CANCELLED)
            elif item.status != DownloadStatus.PAUSED:   # pause ou arrêt de l'appli
                self._set_status(item, DownloadStatus.PAUSED)
        except NotDirectFile:
            item.options["_html_page"] = True
            item.error_message, item.error_retryable = "Page web : analyse via yt-dlp", False
            item.speed, item.eta_seconds = 0.0, 0
            shutil.rmtree(tmp, ignore_errors=True)
            self._set_status(item, DownloadStatus.FAILED)
        except Exception as e:
            raw = f"{type(e).__name__}: {e}"
            msg, retry = classify_error(raw)
            logger.error(f"HTTP {item.filename}: {raw}")
            item.error_message = msg
            item.error_retryable = retry
            item.speed, item.eta_seconds = 0.0, 0
            self._set_status(item, DownloadStatus.FAILED)
        finally:
            self._ctl.pop(did, None)

    def _set_status(self, item: DownloadItem, status: DownloadStatus):
        item.status = status
        self._emit("status_change", item.id, status)

    async def _run(self, item: DownloadItem, tmp: str):
        url, headers, auth, proxy = self._prepare(item)
        force_single = False
        for _ in range(2):
            try:
                await self._attempt(item, tmp, url, headers, auth, proxy, force_single)
                return
            except RangeUnsupported:
                if force_single:
                    raise IOError("Le serveur n'honore pas Range de façon cohérente")
                logger.info("Serveur sans support Range → flux unique")
                shutil.rmtree(tmp, ignore_errors=True)
                force_single = True

    async def _attempt(self, item, tmp, url, headers, auth, proxy, force_single):
        os.makedirs(tmp, exist_ok=True)
        session = self._session(item.num_segments)
        progress_task = None
        tasks: List[asyncio.Task] = []
        try:
            probe = await self._probe(session, url, headers, auth, proxy)
            ctype = {k.lower(): v for k, v in probe["headers"].items()}.get("content-type", "")
            name_guess = detect_filename(probe["url"], probe["headers"]).lower()
            if (ctype.lower().startswith("text/html") and item.filename_auto
                    and not name_guess.endswith((".html", ".htm", ".php", ".asp", ".aspx"))
                    and not item.options.get("allow_html")):
                raise NotDirectFile()
            total = probe["size"]
            ranged = probe["resumable"] and not force_single
            item.resumable = ranged
            item.total_size = total

            # Nom définitif (Content-Disposition / URL finale) si le nom était déduit
            if item.filename_auto:
                name = detect_filename(probe["url"], probe["headers"])
                if name and name != item.filename:
                    item.filename = name
                    item.category = detect_category(name)
                    base = item.options.get("category_base") if item.options else None
                    folder = category_dir(base, item.category) if base else os.path.dirname(item.save_path)
                    item.save_path = os.path.join(folder, name)
                item.filename_auto = False

            # Un fichier distant modifié invalide les morceaux déjà reçus
            meta_path = os.path.join(tmp, "meta.json")
            sig = {"size": total, "etag": probe["headers"].get("ETag", ""),
                   "lm": probe["headers"].get("Last-Modified", "")}
            try:
                with open(meta_path, encoding="utf-8") as f:
                    old = json.load(f)
            except Exception:
                old = None
            if old and {k: old.get(k) for k in sig} != sig:
                shutil.rmtree(tmp, ignore_errors=True)
                os.makedirs(tmp, exist_ok=True)
                old = None

            # Nombre de segments
            if ranged and total > 0:
                min_seg = max(64, int(self.config.get("min_segment_size_kb", 256))) * 1024
                n = max(1, min(int(item.num_segments or 1), 32, total // min_seg))
                if old and old.get("segs"):
                    n = int(old["segs"])               # même découpage qu'avant la pause
            else:
                n = 1
            segs = self._make_segments(total, n, tmp)
            self._restore(segs, ranged)
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump({**sig, "segs": n}, f)

            # Espace disque
            need = max(0, total - sum(s.downloaded for s in segs)) + 16 * 1024 * 1024
            dest_dir = os.path.dirname(item.save_path) or "."
            os.makedirs(dest_dir, exist_ok=True)
            if total > 0 and (free_space(str(TEMP_DIR)) < need or free_space(dest_dir) < total):
                raise OSError("Espace disque insuffisant")

            # Téléchargement parallèle
            progress_task = asyncio.create_task(self._progress(item, segs, total))
            for s in segs:
                if not s.completed:
                    tasks.append(asyncio.create_task(self._segment(
                        session, url, headers, auth, proxy, s, ranged, total)))
            if tasks:
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
                for t in pending:
                    t.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for t in done:
                    exc = t.exception()
                    if exc:
                        raise exc

            progress_task.cancel()
            got = sum(s.downloaded for s in segs)
            item.downloaded_size = got
            if total > 0 and got != total:
                raise IOError(f"Incomplet : {got} / {total} octets")
            if total <= 0:
                item.total_size = got

            # Fusion + remplacement atomique
            if len(segs) > 1:
                self._set_status(item, DownloadStatus.MERGING)
            final = await asyncio.get_running_loop().run_in_executor(
                None, self._finalize, item, segs, total)
            shutil.rmtree(tmp, ignore_errors=True)
            item.speed, item.eta_seconds = 0.0, 0
            item.downloaded_size = item.total_size = os.path.getsize(final)
            item.date_completed = datetime.now().isoformat(timespec="seconds")
            item.status = DownloadStatus.COMPLETED
            self._emit("status_change", item.id, DownloadStatus.COMPLETED)
            self._emit("download_completed", item.id)
        finally:
            extra = [progress_task] if progress_task else []
            for t in tasks + extra:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, *extra, return_exceptions=True)
            await session.close()

    @staticmethod
    def _finalize(item: DownloadItem, segs: List[SegmentInfo], total: int) -> str:
        os.makedirs(os.path.dirname(item.save_path) or ".", exist_ok=True)
        final = claim_unique_path(item.save_path)          # réservation atomique
        if final != item.save_path:
            item.save_path = final
            item.filename = os.path.basename(final)
        tmp_out = final + f".{item.id}.pydm-part"
        try:
            if len(segs) == 1:
                shutil.move(segs[0].temp_file, tmp_out)
            else:
                with open(tmp_out, "wb") as out:
                    for s in segs:
                        with open(s.temp_file, "rb") as f:
                            shutil.copyfileobj(f, out, 1 << 20)
            if total > 0 and os.path.getsize(tmp_out) != total:
                raise IOError("Incomplet : taille finale incorrecte")
            os.replace(tmp_out, final)
        except Exception:
            for f in (tmp_out, final):                     # libère la réservation
                try:
                    if f == tmp_out or os.path.getsize(f) == 0:
                        os.remove(f)
                except OSError:
                    pass
            raise
        return final
