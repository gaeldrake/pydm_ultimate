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


_FERNET = None
_FERNET_READY = False
_FERNET_WARNED = False
# (champ, clair) -> jeton : évite de re-chiffrer tout downloads.json toutes les 2 s.
_ENC_CACHE: Dict[tuple, str] = {}
_ENC_LOCK = threading.Lock()


def _fernet():
    """Instance Fernet mémoïsée (une seule lecture de clé par processus)."""
    global _FERNET, _FERNET_READY
    if _FERNET_READY:
        return _FERNET
    _FERNET_READY = True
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
        _FERNET = Fernet(key)
    except Exception as e:
        logger.warning(f"Clé de chiffrement indisponible: {e}")
        _FERNET = None
    return _FERNET


def _encrypt_cached(f, field: str, value) -> str:
    plain = json.dumps(value, sort_keys=True)
    key = (field, plain)
    with _ENC_LOCK:
        hit = _ENC_CACHE.get(key)
    if hit is not None:
        return hit
    token = "enc:" + f.encrypt(plain.encode()).decode()
    with _ENC_LOCK:
        if len(_ENC_CACHE) > 512:          # borne mémoire (jetons de 200 o)
            _ENC_CACHE.clear()
        _ENC_CACHE[key] = token
    return token


def protect_item_dict(d: dict) -> dict:
    global _FERNET_WARNED
    d = dict(d)
    f = _fernet()
    for k in _SECRET_FIELDS:
        v = d.get(k)
        if not v:
            continue
        if f is None:
            # Pas de `cryptography` : on ne persiste JAMAIS en clair. Les
            # identifiants restent utilisables en mémoire pour la session.
            if not _FERNET_WARNED:
                _FERNET_WARNED = True
                logger.warning(
                    "`cryptography` est absent : les identifiants FTP et les "
                    "en-têtes d'authentification ne seront PAS mémorisés entre "
                    "deux lancements (pip install cryptography).")
            d[k] = "" if k == "ftp_password" else {}
        else:
            d[k] = _encrypt_cached(f, k, v)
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
            # Filtres insensibles à la casse (les anciennes lignes ne sont pas
            # normalisées) : index dédiés pour que la recherche SQL reste rapide.
            for col in ("type", "status", "category"):
                self._conn.execute(
                    f"CREATE INDEX IF NOT EXISTS idx_h_{col}_nocase "
                    f"ON history({col} COLLATE NOCASE)")

            self._conn.commit()

    # ── Migration JSON → SQLite ───────────────────────────────

    def _migrate_from_json(self):
        """Import history.json au premier lancement, puis ARCHIVE le fichier.

        L'archivage est indispensable : sans lui, vider l'historique puis
        redémarrer ré-importait les anciennes entrées (la table étant vide).
        """
        try:
            if not HISTORY_FILE.exists():
                return
            with self._lock:
                cur = self._conn.execute("SELECT COUNT(*) FROM history")
                already = cur.fetchone()[0] > 0
            if already:
                self._archive_legacy_json("base déjà peuplée")
                return
            try:
                with open(HISTORY_FILE, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError) as e:
                logger.error(f"history.json illisible, archivé tel quel: {e}")
                self._archive_legacy_json("fichier illisible")
                return
            if not isinstance(data, list) or not data:
                self._archive_legacy_json("fichier vide")
                return
            with self._lock:
                for entry in data:
                    self._insert_entry_nolock(entry)
                self._conn.commit()
            logger.info("Migration: %d entrées d'historique importées de JSON "
                        "vers SQLite", len(data))
            self._archive_legacy_json("migration terminée")
        except Exception as e:
            logger.error(f"Migration history échouée: {e}")

    @staticmethod
    def _archive_legacy_json(reason: str):
        """Renomme history.json en history.json.migrated (jamais ré-importé)."""
        target = HISTORY_FILE.with_name(HISTORY_FILE.name + ".migrated")
        try:
            os.replace(HISTORY_FILE, target)
            logger.info("history.json archivé (%s) → %s", reason, target.name)
        except OSError as e:
            logger.warning(f"Archivage de history.json impossible: {e}")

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
                f"SELECT id,{','.join(self.HISTORY_COLS)} FROM history "
                f"ORDER BY id DESC LIMIT ?",
                (int(limit),),
            )
            rows = cur.fetchall()
        return [self._row(r) for r in rows]

    def iter_history(self, batch: int = 500):
        """Itère TOUTES les lignes (curseur par clé : stable même si des
        téléchargements se terminent pendant l'export)."""
        last = 0
        sql = (f"SELECT id,{','.join(self.HISTORY_COLS)} FROM history "
               f"WHERE id > ? ORDER BY id ASC LIMIT ?")
        while True:
            with self._lock:
                rows = self._conn.execute(sql, (last, int(batch))).fetchall()
            if not rows:
                return
            for r in rows:
                yield self._row(r)
            last = rows[-1][0]

    def _row(self, r) -> dict:
        d = dict(zip(("id",) + self.HISTORY_COLS, r))
        try:
            d["size"] = int(d.get("size") or 0)
        except (TypeError, ValueError):
            d["size"] = 0
        return d

    # ── Filtres SQL (source unique pour l'UI et l'export) ──────

    _ALL_WORDS = ("", "all", "all types", "all status", "all categories",
                  "tous les types", "tous les statuts", "toutes catégories",
                  "toutes les catégories")

    def _where(self, query: str = "", type_filter: str = "",
               status_filter: str = "", category: str = "") -> tuple:
        clauses: List[str] = []
        params: List[Any] = []
        if query:
            clauses.append("(filename LIKE ? OR url LIKE ?)")
            like = f"%{query}%"
            params += [like, like]
        for column, value in (("type", type_filter), ("status", status_filter),
                              ("category", category)):
            if value and str(value).strip().lower() not in self._ALL_WORDS:
                clauses.append(f"{column} = ? COLLATE NOCASE")
                params.append(str(value).strip())
        return ((" WHERE " + " AND ".join(clauses)) if clauses else ""), params

    def search_history(
        self,
        query: str = "",
        type_filter: str = "",
        status_filter: str = "",
        category: str = "",
        limit: int = 500,
        offset: int = 0,
    ) -> List[dict]:
        """Recherche indexée + pagination (remplace le scan Python de l'UI)."""
        where, params = self._where(query, type_filter, status_filter, category)
        sql = (f"SELECT id,{','.join(self.HISTORY_COLS)} FROM history{where} "
               f"ORDER BY id DESC LIMIT ? OFFSET ?")
        with self._lock:
            rows = self._conn.execute(
                sql, params + [int(limit), int(offset)]).fetchall()
        return [self._row(r) for r in rows]

    def count_history(
        self,
        query: str = "",
        type_filter: str = "",
        status_filter: str = "",
        category: str = "",
    ) -> int:
        where, params = self._where(query, type_filter, status_filter, category)
        with self._lock:
            cur = self._conn.execute(f"SELECT COUNT(*) FROM history{where}", params)
            return int(cur.fetchone()[0] or 0)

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

    def delete_history(self, url: str = "", timestamp: str = "",
                       entry_id: int = None):
        """Supprime une entrée : par `id` si connu, sinon (url, timestamp)."""
        with self._lock:
            if entry_id is not None:
                self._conn.execute("DELETE FROM history WHERE id = ?",
                                   (int(entry_id),))
            else:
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