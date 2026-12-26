"""
PyDM Ultimate v4.2 — Moteur vidéo/audio (yt-dlp)

Toute la configuration d'un téléchargement vit dans `item.options`
(surcharge) avec repli sur les réglages globaux. Les pages YouTube et
Réseaux sociaux passent désormais par le même DownloadManager que le reste.

  • pause  = arrêt propre, fichiers .part conservés (yt-dlp reprend seul)
  • cancel = suppression des SEULS fichiers de ce téléchargement
  • progression agrégée (flux vidéo + audio), statut « Fusion » réel
  • playlists (is_playlist / playlist_items), clips, formats, sous-titres
"""

import glob
import logging
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

import yt_dlp

from models import DownloadItem, DownloadStatus
from services import info_cache
from services.youtube_utils import (
    build_audio_format_selector, classify_error, parse_timecode,
    validate_playlist_items,
)
from utils import free_space, remove_files

logger = logging.getLogger("PyDM_Ultimate")

_BEST_WORDS = {"", "best", "best available", "meilleure qualité", "meilleure", "max"}
_AUDIO_CODECS = {"mp3", "m4a", "flac", "wav", "aac", "opus"}


class _Stop(yt_dlp.utils.DownloadCancelled):
    pass


class _QuietLogger:
    def debug(self, m):   logger.debug(m)
    def info(self, m):    logger.debug(m)
    def warning(self, m): logger.debug(m)
    def error(self, m):   logger.debug(m)


def has_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg"))


def quality_height(quality: str) -> Optional[int]:
    """'1080p (Full HD)' -> 1080 ; 'best' / 'Best Available' -> None."""
    q = (quality or "").strip().lower()
    if q in _BEST_WORDS:
        return None
    m = re.search(r"(\d{3,4})", q)
    return int(m.group(1)) if m else None


class VideoEngine:
    def __init__(self, config, throttle=None):
        self.config = config
        self._callbacks: Dict[str, Callable] = {}
        self._reasons: Dict[str, str] = {}          # did -> pause | cancel
        self._running = set()
        self._lock = threading.Lock()

    # ── Callbacks / contrôle ─────────────────────────────────────

    def set_callback(self, event: str, cb: Callable):
        self._callbacks[event] = cb

    def _emit(self, event: str, *args):
        cb = self._callbacks.get(event)
        if cb:
            try:
                cb(*args)
            except Exception as e:                      # pragma: no cover
                logger.error(f"Video callback erreur ({event}): {e}")

    def reset(self, did: str):
        with self._lock:
            self._reasons.pop(did, None)

    def stop(self, did: str, reason: str):
        with self._lock:
            self._reasons[did] = reason

    def pause(self, did: str):
        self.stop(did, "pause")

    def cancel(self, did: str):
        self.stop(did, "cancel")

    def is_running(self, did: str) -> bool:
        return did in self._running

    def _set_status(self, item, status):
        item.status = status
        self._emit("status_change", item.id, status)

    # ── Options ──────────────────────────────────────────────────

    def _o(self, item: DownloadItem, key: str, cfg_key: str = None, default=None):
        """Valeur : item.options[key] si présent, sinon réglage global."""
        v = (item.options or {}).get(key)
        if v is not None:
            return v
        return self.config.get(cfg_key or key, default)

    def _build_opts(self, item: DownloadItem, max_workers: int = 3, tracker=None) -> dict:
        kind = "audio" if item.video_extract_audio else "video"
        ffmpeg = has_ffmpeg()
        quality = item.video_quality or self.config.get("yt_video_quality")
        height = quality_height(quality)
        vfmt = str(self._o(item, "format", "yt_video_format", "MP4")).lower()
        afmt = str(self._o(item, "audio_format", "yt_audio_format", "MP3")).lower()
        if afmt not in _AUDIO_CODECS:
            afmt = "mp3"
        aq = str(self._o(item, "audio_quality", "yt_audio_quality", "320 kbps")).split()[0]
        aq = aq if aq.isdigit() else "320"
        subs = bool(self._o(item, "subs", "yt_write_subs", False)) and kind == "video"
        sub_lang = str(self._o(item, "sub_lang", "yt_sub_lang", "en"))
        embed_thumb = bool(self._o(item, "embed_thumb", "yt_embed_thumbnail", True)) and ffmpeg
        sponsor = bool(self._o(item, "sponsorblock", "yt_sponsorblock", False)) and ffmpeg
        sb_cats = self._o(item, "sponsorblock_categories", "yt_sponsorblock_categories",
                          ["sponsor", "selfpromo", "interaction"])
        chapters = bool(self._o(item, "embed_chapters", "yt_embed_chapters", False)) and ffmpeg
        pref_lang = str(self._o(item, "preferred_audio_lang", "yt_preferred_audio_lang", ""))
        clip_start = parse_timecode(str(self._o(item, "clip_start", None, "") or ""))
        clip_end = parse_timecode(str(self._o(item, "clip_end", None, "") or ""))
        is_playlist = bool(item.is_playlist)

        save_dir = item.save_dir or self.config.get("download_directory")
        if item.options.get("playlist_folder", self.config.get("yt_prefer_playlist_folder", True)) \
                and is_playlist:
            outtmpl = str(Path(save_dir) / "%(playlist_title).80B"
                          / "%(playlist_index)02d - %(title).120B.%(ext)s")
        else:
            outtmpl = str(Path(save_dir) / "%(title).150B.%(ext)s")

        opts = {
            "quiet": True, "no_warnings": True, "noprogress": True,
            "logger": _QuietLogger(),
            "retries": int(self.config.get("retry_attempts", 5)),
            "fragment_retries": 10,
            "socket_timeout": int(self.config.get("connection_timeout", 30)),
            "concurrent_fragment_downloads": max(2, 12 // max(1, max_workers)),
            "http_chunk_size": 10 * 1024 * 1024,
            "windowsfilenames": True,
            "overwrites": False,
            "continuedl": True,
            "update_self": False,
            "nocheckcertificate": not self.config.get("verify_ssl", True),
            "outtmpl": outtmpl,
            "noplaylist": not is_playlist,
            "progress_hooks": [tracker.progress_hook] if tracker else [],
            "postprocessor_hooks": [tracker.pp_hook] if tracker else [],
        }
        if is_playlist:
            opts["ignoreerrors"] = "only_download"
            if item.playlist_items and validate_playlist_items(item.playlist_items):
                opts["playlist_items"] = item.playlist_items

        # Réseau / authentification
        proxy = self._o(item, "proxy", "proxy", "")
        if proxy:
            opts["proxy"] = proxy
        cookie_file = self._o(item, "cookie_file", "cookie_file", "")
        if cookie_file and os.path.exists(cookie_file):
            opts["cookiefile"] = cookie_file
        browser = self._o(item, "browser_cookies", "browser_cookies", "")
        if browser:
            opts["cookiesfrombrowser"] = (str(browser).lower(),)
        if self.config.get("speed_limit_enabled") and (self.config.get("speed_limit_kbps") or 0) > 0:
            opts["ratelimit"] = int(self.config.get("speed_limit_kbps")) * 1024
        if self.config.get("use_aria2c") and shutil.which("aria2c"):
            opts["external_downloader"] = "aria2c"
            opts["external_downloader_args"] = {"aria2c": ["-x", "16", "-s", "16", "-k", "1M"]}
        if self._o(item, "use_archive", "yt_use_download_archive", False):
            opts["download_archive"] = str(Path(save_dir) / ".downloaded_archive.txt")
        if self._o(item, "write_description", "yt_write_description", False):
            opts["writedescription"] = True
        if item.headers:
            opts["http_headers"] = dict(item.headers)

        # Clip
        if clip_start is not None or clip_end is not None:
            opts["download_ranges"] = yt_dlp.utils.download_range_func(
                None, [(clip_start or 0, clip_end)])
            opts["force_keyframes_at_cuts"] = True

        pp: List[dict] = []
        if subs:
            opts.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=[sub_lang])
            if ffmpeg:
                pp.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})

        if sponsor:
            pp.append({"key": "SponsorBlock", "categories": sb_cats, "when": "after_filter"})
            pp.append({"key": "ModifyChapters", "remove_sponsor_segments": sb_cats})

        prefs = [p.strip() for p in pref_lang.split(",") if p.strip()]
        audio_sel = build_audio_format_selector(prefs, base="bestaudio")

        if kind == "audio":
            opts["format"] = audio_sel + "/best"
            if ffmpeg:
                pp.append({"key": "FFmpegExtractAudio", "preferredcodec": afmt,
                           "preferredquality": aq})
                if embed_thumb and afmt in ("mp3", "m4a", "opus", "flac"):
                    opts["writethumbnail"] = True
                    pp.append({"key": "FFmpegMetadata", "add_chapters": chapters, "add_metadata": True})
                    pp.append({"key": "EmbedThumbnail"})
                elif chapters:
                    pp.append({"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True})
            else:
                logger.warning("FFmpeg absent : audio téléchargé sans conversion")
        else:
            h = f"[height<={height}]" if height else ""
            if ffmpeg:
                opts["format"] = f"bestvideo{h}+({audio_sel})/best{h}/best"
                opts["merge_output_format"] = vfmt
                if vfmt == "webm":
                    opts["format_sort"] = ["res", "vcodec:vp9", "acodec:opus"]
                elif vfmt in ("mp4", "mov"):
                    opts["format_sort"] = ["res", "vcodec:h264", "acodec:m4a"]
                else:
                    opts["format_sort"] = ["res"]
                if embed_thumb and vfmt in ("mp4", "mkv", "mov"):
                    opts["writethumbnail"] = True
                    pp.append({"key": "FFmpegMetadata", "add_chapters": chapters, "add_metadata": True})
                    pp.append({"key": "EmbedThumbnail"})
                elif chapters:
                    pp.append({"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True})
            else:
                logger.warning("FFmpeg absent : format unique (sans fusion)")
                opts["format"] = f"best{h}/best"
        opts["postprocessors"] = pp
        return opts

    # ── Suivi de progression ─────────────────────────────────────

    class _Tracker:
        def __init__(self, engine, item):
            self.e, self.item = engine, item
            self.streams: Dict[str, List[int]] = {}      # id -> [téléchargé, total]
            self.files: List[str] = []
            self._started = False

        def _check_stop(self):
            r = self.e._reasons.get(self.item.id)
            if r:
                raise _Stop(r)

        def progress_hook(self, d):
            self._check_stop()
            fn = d.get("filename") or ""
            if fn and fn not in self.files:
                self.files.append(fn)
                self.item.options["_files"] = list(self.files)
            key = fn or "x"
            st = d.get("status")
            done = d.get("downloaded_bytes") or 0
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if st == "finished":
                total = done = max(done, total)
            self.streams[key] = [done, total]
            it = self.item
            if not self._started:
                self._started = True
                self.e._set_status(it, DownloadStatus.DOWNLOADING)
            it.downloaded_size = sum(v[0] for v in self.streams.values())
            tot = sum(v[1] for v in self.streams.values())
            if tot > 0:
                it.total_size = max(tot, it.downloaded_size)
            if st == "downloading":
                it.speed = d.get("speed") or 0
                it.eta_seconds = int(d.get("eta") or 0)
                info = d.get("info_dict") or {}
                if info.get("playlist_index") and info.get("n_entries"):
                    it.playlist_total = int(info["n_entries"])
                    it.video_title = f"{info['playlist_index']}/{info['n_entries']} — {info.get('title', '')}"
                elif info.get("title"):
                    it.video_title = info["title"]
                self.e._emit("progress_update", it.id, it.downloaded_size, it.speed, it.eta_seconds)

        def pp_hook(self, d):
            self._check_stop()
            if d.get("status") == "started" and self.item.status != DownloadStatus.MERGING:
                self.item.speed, self.item.eta_seconds = 0.0, 0
                self.e._set_status(self.item, DownloadStatus.MERGING)

    # ── Téléchargement (thread) ──────────────────────────────────

    def download(self, item: DownloadItem, max_workers: int = 3) -> None:
        did = item.id
        with self._lock:
            self._running.add(did)
        tracker = self._Tracker(self, item)
        try:
            if self._reasons.get(did):
                raise _Stop(self._reasons[did])
            save_dir = item.save_dir or self.config.get("download_directory")
            os.makedirs(save_dir, exist_ok=True)
            if free_space(save_dir) < 200 * 1024 * 1024:
                raise OSError("Espace disque insuffisant")
            item.error_message, item.error_retryable = "", False
            self._set_status(item, DownloadStatus.EXTRACTING)
            opts = self._build_opts(item, max_workers, tracker)
            info = self._run(item, opts)
            self._finish(item, info, save_dir)
            self._set_status(item, DownloadStatus.COMPLETED)
            self._emit("download_completed", did)
            logger.info(f"Vidéo terminée: {item.filename}")
        except yt_dlp.utils.DownloadCancelled:
            reason = self._reasons.get(did) or "pause"
            item.speed, item.eta_seconds = 0.0, 0
            if reason == "cancel":
                self._cleanup(tracker.files)
                self._set_status(item, DownloadStatus.CANCELLED)
            else:
                self._set_status(item, DownloadStatus.PAUSED)
        except Exception as e:
            if self._reasons.get(did):                      # exception causée par l'arrêt
                reason = self._reasons[did]
                if reason == "cancel":
                    self._cleanup(tracker.files)
                self._set_status(item, DownloadStatus.CANCELLED if reason == "cancel"
                                 else DownloadStatus.PAUSED)
            else:
                msg, retry = classify_error(str(e))
                logger.error(f"Vidéo échouée: {e}")
                item.error_message, item.error_retryable = msg, retry
                item.speed, item.eta_seconds = 0.0, 0
                self._set_status(item, DownloadStatus.FAILED)
        finally:
            with self._lock:
                self._running.discard(did)
                self._reasons.pop(did, None)

    def _run(self, item: DownloadItem, opts: dict):
        cached = None if item.is_playlist else info_cache.get(item.url)
        def attempt(o, use_cache):
            with yt_dlp.YoutubeDL(o) as ydl:
                if use_cache and cached is not None:
                    try:
                        return ydl.process_ie_result(cached, download=True)
                    except yt_dlp.utils.DownloadCancelled:
                        raise
                    except Exception:
                        pass
                return ydl.extract_info(item.url, download=True)
        try:
            return attempt(opts, True)
        except yt_dlp.utils.DownloadCancelled:
            raise
        except yt_dlp.utils.DownloadError as e:
            if "Requested format is not available" in str(e) and opts.get("format") != "best":
                o2 = dict(opts, format="best")
                o2.pop("format_sort", None)
                return attempt(o2, False)
            raise

    def _finish(self, item: DownloadItem, info: Optional[dict], save_dir: str):
        if not info:
            raise RuntimeError("Aucune information retournée (aucun format)")
        entries = [e for e in (info.get("entries") or []) if e] if info.get("entries") is not None else None
        def paths(i):
            out = []
            for rd in (i.get("requested_downloads") or []):
                fp = rd.get("filepath") or rd.get("_filename")
                if fp:
                    out.append(fp)
            return out
        if entries is not None:                              # playlist
            files = [p for e in entries for p in paths(e) if os.path.exists(p)]
            total_entries = int(info.get("playlist_count") or len(info.get("entries") or []))
            if not files:
                raise RuntimeError("Aucun élément de la playlist n'a pu être téléchargé")
            item.total_size = item.downloaded_size = sum(os.path.getsize(p) for p in files)
            item.save_dir = os.path.dirname(files[0])
            item.save_path = item.save_dir
            item.filename = info.get("title") or os.path.basename(item.save_dir)
            failed = total_entries - len(entries)
            if failed > 0:
                item.error_message = f"{failed} élément(s) ignoré(s)"
        else:
            files = [p for p in paths(info) if os.path.exists(p)]
            if not files:
                raise RuntimeError("Fichier final introuvable")
            final = files[0]
            item.save_path = final
            item.save_dir = os.path.dirname(final)
            item.filename = os.path.basename(final)
            item.total_size = item.downloaded_size = os.path.getsize(final)
        item.video_title = info.get("title") or item.video_title
        item.speed, item.eta_seconds = 0.0, 0
        item.date_completed = datetime.now().isoformat(timespec="seconds")

    @staticmethod
    def _cleanup(stream_files: List[str]):
        """Supprime uniquement les fichiers (.part, .ytdl, fragments…) de CE téléchargement."""
        for fn in stream_files:
            remove_files(glob.glob(glob.escape(fn) + "*"))
