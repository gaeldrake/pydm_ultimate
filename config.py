"""
PyDM Ultimate v4.2 — Config Manager & Download Database

Deux responsabilités séparées :
  • ConfigManager  — settings.json (dict de préférences utilisateur)
  • DownloadDatabase — deux stores :
      1. downloads.json  — file d'attente / état des téléchargements
      2. history.sqlite  — historique indexé (recherche SQL, plus de scan Python)
"""

import json
import logging
import os
import secrets
import sqlite3
import threading
from typing import Any, Dict, List

from constants import (
    APP_DIR,
    CONFIG_FILE,
    DOWNLOADS_DB,
    HISTORY_FILE,
    HISTORY_DB,
    DEFAULT_SETTINGS,
)
from models import DownloadItem, DownloadStatus

logger = logging.getLogger("PyDM_Ultimate")


# ── Atomic JSON write ──────────────────────────────────────────

def _atomic_write_json(path, data):
    """Write JSON atomically via temp file + os.replace.

    Évite un fichier tronqué si l'app crash en pleine écriture
    (ex. fermeture Windows pendant un save).
    """
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


# ── ConfigManager ───────────────────────────────────────────────

class ConfigManager:
    def __init__(self):
        self._lock = threading.RLock()
        self.settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._load()
        if not self.settings.get("api_token"):
            self.settings["api_token"] = secrets.token_urlsafe(24)
            self.save()

    def _load(self):
        try:
            if CONFIG_FILE.exists():
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self.settings.update(data)
        except Exception as e:
            logger.error(f"Erreur chargement config: {e}")

    def save(self):
        with self._lock:
            try:
                _atomic_write_json(CONFIG_FILE, self.settings)
            except Exception as e:
                logger.error(f"Erreur sauvegarde config: {e}")

    def get(self, key: str, default=None):
        with self._lock:
            return self.settings.get(key, DEFAULT_SETTINGS.get(key, default))

    def set(self, key: str, value: Any):
        with self._lock:
            self.settings[key] = value
            self.save()

    def update(self, values: Dict[str, Any]):
        """Applique plusieurs clés puis écrit le disque une seule fois."""
        with self._lock:
            self.settings.update(values)
            self.save()


# ── Secrets (mot de passe FTP, en-têtes d'auth) ─────────────────
# Chiffrés avec Fernet si `cryptography` est installé ; sinon NON persistés.

_KEY_FILE = APP_DIR / ".secret.key"
_SECRET_FIELDS = ("ftp_password", "headers")


def _fernet():
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return None
    try:
        if _KEY_FILE.exists():
            key = _KEY_FILE.read_bytes()
        else:
            key = Fernet.generate_key()
            fd = os.open(str(_KEY_FILE), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(key)
        return Fernet(key)
    except Exception as e:
        logger.warning(f"Clé de chiffrement indisponible: {e}")
        return None


def protect_item_dict(d: dict) -> dict:
    d = dict(d)
    f = _fernet()
    for k in _SECRET_FIELDS:
        v = d.get(k)
        if not v:
            continue
        if f is None:
            d[k] = "" if k == "ftp_password" else {}
        else:
            d[k] = "enc:" + f.encrypt(json.dumps(v).encode()).decode()
    return d


def reveal_item_dict(d: dict) -> dict:
    d = dict(d)
    f = None
    for k in _SECRET_FIELDS:
        v = d.get(k)
        if isinstance(v, str) and v.startswith("enc:"):
            f = f or _fernet()
            try:
                d[k] = json.loads(f.decrypt(v[4:].encode()).decode()) if f else ("" if k == "ftp_password" else {})
            except Exception:
                d[k] = "" if k == "ftp_password" else {}
    return d


# ── DownloadDatabase ────────────────────────────────────────────

class DownloadDatabase:
    # Colonnes de history. Source unique de vérité : utilisée par
    # CREATE TABLE, INSERT, SELECT et CREATE INDEX.
    # NE PAS renommer — l'application utilise 'filename' partout.
    HISTORY_COLS = (
        "timestamp", "filename", "url", "size", "date",
        "path", "category", "type", "platform", "status",
    )
    HISTORY_INDEXED = ("filename", "url", "category", "type", "platform", "status")

    def __init__(self):
        self._lock = threading.Lock()
        self._db_path = HISTORY_DB
        self._conn = sqlite3.connect(
            str(self._db_path), check_same_thread=False, timeout=10.0,
        )
        # WAL = lectures concurrentes + écritures non bloquantes
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._ensure_schema()
        self._migrate_from_json()

    # ── Schema ────────────────────────────────────────────────

    def _ensure_schema(self):
        """Create the history table + indexes.

        Tolère une DB existante créée par une version précédente
        (colonnes manquantes ou en trop) via ALTER TABLE ADD COLUMN.
        """
        cols_sql = ", ".join(
            f"{c} INTEGER DEFAULT 0" if c == "size" else f"{c} TEXT"
            for c in self.HISTORY_COLS)
        with self._lock:
            self._conn.execute(f"""
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    {cols_sql}
                )
            """)

            # Détecte les colonnes manquantes (ancien schéma)
            cur = self._conn.execute("PRAGMA table_info(history)")
            existing = {row[1] for row in cur.fetchall()}
            for col in self.HISTORY_COLS:
                if col not in existing:
                    try:
                        self._conn.execute(
                            f"ALTER TABLE history ADD COLUMN {col} TEXT")
                        logger.info(
                            f"Migration history: colonne '{col}' ajoutée")
                    except sqlite3.OperationalError as e:
                        logger.warning(f"Impossible d'ajouter '{col}': {e}")

            # Index uniquement sur les colonnes réellement présentes
            cur = self._conn.execute("PRAGMA table_info(history)")
            existing = {row[1] for row in cur.fetchall()}
            for col in self.HISTORY_INDEXED:
                if col in existing:
                    self._conn.execute(
                        f"CREATE INDEX IF NOT EXISTS idx_h_{col} "
                        f"ON history({col})")

            self._conn.commit()

    # ── Migration JSON → SQLite ───────────────────────────────

    def _migrate_from_json(self):
        """Import history.json au premier lancement uniquement."""
        try:
            if not HISTORY_FILE.exists():
                return
            with self._lock:
                cur = self._conn.execute("SELECT COUNT(*) FROM history")
                if cur.fetchone()[0] > 0:
                    return  # DB déjà peuplée → pas de ré-import
            with open(HISTORY_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list) or not data:
                return
            with self._lock:
                for entry in data:
                    self._insert_entry_nolock(entry)
                self._conn.commit()
            logger.info(
                f"Migration: {len(data)} entrées d'historique importées "
                f"de JSON vers SQLite")
        except Exception as e:
            logger.error(f"Migration history échouée: {e}")

    def _insert_entry_nolock(self, e: dict):
        """INSERT sans acquisition de lock (le caller doit le tenir)."""
        placeholders = ",".join("?" * len(self.HISTORY_COLS))
        cols = ",".join(self.HISTORY_COLS)
        self._conn.execute(
            f"INSERT INTO history ({cols}) VALUES ({placeholders})",
            (
                e.get("timestamp", e.get("date", "")),
                # Tolère 'title' dans les vieux JSON qui utilisaient ce nom
                e.get("filename", e.get("title", "")),
                e.get("url", ""),
                int(e.get("size", 0) or 0),
                e.get("date", ""),
                e.get("path", ""),
                e.get("category", ""),
                e.get("type", ""),
                e.get("platform", ""),
                e.get("status", "completed"),
            ),
        )

    # ── Downloads (JSON, pas SQLite) ──────────────────────────

    def save_downloads(self, downloads: List[DownloadItem]):
        with self._lock:
            try:
                _atomic_write_json(
                    DOWNLOADS_DB,
                    [protect_item_dict(d.to_dict()) for d in downloads])
            except Exception as e:
                logger.error(f"Sauvegarde downloads erreur: {e}")

    def load_downloads(self) -> List[DownloadItem]:
        with self._lock:
            try:
                if DOWNLOADS_DB.exists():
                    with open(DOWNLOADS_DB, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    items: List[DownloadItem] = []
                    for d in data:
                        try:
                            item = DownloadItem.from_dict(reveal_item_dict(d))
                            # Les statuts "actifs" deviennent PAUSED au
                            # redémarrage : le worker n'existe plus.
                            if item.status in (
                                DownloadStatus.DOWNLOADING,
                                DownloadStatus.MERGING,
                                DownloadStatus.EXTRACTING,
                            ):
                                item.status = DownloadStatus.PAUSED
                            items.append(item)
                        except Exception as e:
                            logger.warning(
                                f"Download ignoré (corrompu): {e}")
                    return items
            except Exception as e:
                logger.error(f"Chargement downloads erreur: {e}")
        return []

    # ── History (SQLite) ──────────────────────────────────────

    def save_history(self, history: List[dict]):
        """Rewrite the whole table (rare). Gardé pour compatibilité."""
        with self._lock:
            self._conn.execute("DELETE FROM history")
            for e in history:
                self._insert_entry_nolock(e)
            self._conn.commit()

    def append_history(self, entry: dict):
        """Insert one entry — méthode préférée (O(1) au lieu de O(N))."""
        with self._lock:
            self._insert_entry_nolock(entry)
            self._conn.commit()

    def load_history(self, limit: int = 1000) -> List[dict]:
        with self._lock:
            cur = self._conn.execute(
                f"SELECT {','.join(self.HISTORY_COLS)} FROM history "
                f"ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = cur.fetchall()
        return [self._row(r) for r in rows]

    def _row(self, r) -> dict:
        d = dict(zip(self.HISTORY_COLS, r))
        try:
            d["size"] = int(d.get("size") or 0)
        except (TypeError, ValueError):
            d["size"] = 0
        return d

    def search_history(
        self,
        query: str = "",
        type_filter: str = "",
        status_filter: str = "",
        limit: int = 300,
    ) -> List[dict]:
        sql = f"SELECT {','.join(self.HISTORY_COLS)} FROM history WHERE 1=1"
        params: List[Any] = []
        if query:
            sql += " AND (filename LIKE ? OR url LIKE ?)"
            like = f"%{query}%"
            params += [like, like]
        if type_filter and type_filter.lower() not in ("all", "all types"):
            sql += " AND UPPER(type) = ?"
            params.append(type_filter.upper())
        if status_filter and status_filter.lower() not in ("all", "all status"):
            sql += " AND status = ?"
            params.append(status_filter.lower())
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            cur = self._conn.execute(sql, params)
            rows = cur.fetchall()
        return [self._row(r) for r in rows]

    def history_stats(self) -> dict:
        """Stats agrégées — utilisé par HistoryPage / StartPage."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT COUNT(*), "
                "SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), "
                "SUM(CAST(size AS INTEGER)) FROM history")
            total, completed, total_bytes = cur.fetchone()
        total = int(total or 0)
        completed = int(completed or 0)
        return {
            "total": total,
            "completed": completed,
            "failed": total - completed,
            "bytes": int(total_bytes or 0),
        }

    def delete_history(self, url: str, timestamp: str):
        """Supprime une entrée identifiée par (url, timestamp)."""
        with self._lock:
            self._conn.execute(
                "DELETE FROM history WHERE url = ? AND timestamp = ?",
                (url, timestamp))
            self._conn.commit()

    def clear_history(self):
        with self._lock:
            self._conn.execute("DELETE FROM history")
            self._conn.commit()

    # ── Lifecycle ─────────────────────────────────────────────

    def close(self):
        """Ferme la connexion SQLite (flush WAL)."""
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass