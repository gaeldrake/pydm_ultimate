"""Tests de non-régression des correctifs v4.3 (voir AUDIT.md).

Chaque test correspond à un défaut identifié lors de l'audit ; il doit rester
vert pour éviter la réapparition du bug.
"""
import csv
import json
import os
import subprocess
import sys
import tempfile

from conftest_helpers import run_tests

HOME = tempfile.mkdtemp(prefix="pydm_home_reg_")
os.environ["HOME"] = HOME
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication  # noqa: E402

APP = QCoreApplication.instance() or QCoreApplication([])

import extension.generator as generator  # noqa: E402
from config import ConfigManager, DownloadDatabase, protect_item_dict, reveal_item_dict  # noqa: E402
from constants import (AUDIO_FORMATS, HISTORY_FILE, VIDEO_FORMATS,  # noqa: E402
                       VIDEO_QUALITY_CHOICES, quality_height, quality_key)
from engines.video_engine import VideoEngine  # noqa: E402
from managers.download_manager import (DownloadManager,  # noqa: E402
                                       PLACEHOLDER_FILENAME)
from models import DownloadItem, DownloadStatus, DownloadType  # noqa: E402
from services.youtube_utils import (normalize_playlist_items,  # noqa: E402
                                    validate_playlist_items)
from utils import csv_safe  # noqa: E402

DL = tempfile.mkdtemp(prefix="pydm_reg_dl_")
_LEGACY_ARCHIVE = HISTORY_FILE.with_name(HISTORY_FILE.name + ".migrated")
_MANAGERS = []


# ── Aides ────────────────────────────────────────────────────────

def _clean_history():
    db = DownloadDatabase()
    db.clear_history()
    db.close()
    for f in (HISTORY_FILE, _LEGACY_ARCHIVE):
        try:
            f.unlink()
        except OSError:
            pass


def _mgr(**cfg):
    c = ConfigManager()
    c.update({"download_directory": tempfile.mkdtemp(dir=DL),
              "auto_categorize": False, "auto_retry_failed": False,
              "max_concurrent_downloads": 2, **cfg})
    m = DownloadManager(c)
    _MANAGERS.append(m)
    return m


def _shutdown_all():
    while _MANAGERS:
        try:
            _MANAGERS.pop().shutdown()
        except Exception:
            pass


ENTRY = {"timestamp": "2024-01-01T00:00:00", "filename": "vieux.mp4",
         "url": "http://exemple.invalide/vieux.mp4", "size": 123,
         "date": "2024-01-01T00:00:00", "path": "/tmp/vieux.mp4",
         "category": "Video", "type": "HTTP", "platform": "http",
         "status": "completed"}


# ── B1 — Pillow ne doit pas être requis au démarrage ────────────

def test_generator_pillow_est_importe_paresseusement():
    """L'import de l'application ne doit pas tirer Pillow (sinon : crash)."""
    code = "import sys, extension.generator; print('PIL' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, cwd=os.path.dirname(os.path.dirname(__file__)),
                         env={**os.environ, "HOME": HOME})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False", out.stdout


def test_generer_extension_sans_pillow_degrade_proprement():
    """Sans Pillow : extension générée SANS icônes, pas d'exception."""
    orig = generator._pil
    generator._pil = lambda: (None, None)
    try:
        r = generator.generate_browser_extension(9876, "jeton", 8080)
    finally:
        generator._pil = orig
    assert r["icons"] is False
    from constants import CHROME_DIR, FIREFOX_DIR
    for d in (CHROME_DIR, FIREFOX_DIR):
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        assert "icons" not in manifest
        assert (d / "popup.html").exists() and (d / "config.js").exists()


def test_requirements_et_deps_contiennent_pillow():
    """Garde-fou : l'installation documentée doit installer Pillow."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    req = open(os.path.join(root, "requirements.txt"), encoding="utf-8").read().lower()
    assert "pillow" in req
    import main
    # Pillow est déclaré ET facultatif : son absence ne doit pas bloquer le
    # démarrage (dégradation de la génération d'icônes seulement).
    assert "PIL" in main._OPTIONAL_DEPS and "PIL" not in main._REQUIRED_DEPS


# ── M3 — une seule table de qualités ────────────────────────────

def test_table_des_qualites_coherente():
    labels = [label for label, _ in VIDEO_QUALITY_CHOICES]
    assert len(labels) == len(set(labels)), labels
    assert "1080p (Full HD)" in labels and "2160p (4K)" in labels
    for label, height in VIDEO_QUALITY_CHOICES:
        assert quality_height(label) == height, (label, height)
    # formats : 4 vidéo / 6 audio (contrat des pages)
    assert len(VIDEO_FORMATS) == 4 and len(AUDIO_FORMATS) == 6


def test_cle_de_qualite_ignore_le_libelle():
    assert quality_key("1080p") == quality_key("1080p (Full HD)") == 1080
    assert quality_key("best") == quality_key("Meilleure qualité") is None
    assert quality_key(None) is None and quality_key("") is None


def test_doublon_detecte_entre_deux_libelles():
    """Même URL + « 1080p » puis « 1080p (Full HD) » → un seul téléchargement."""
    m = _mgr()
    url = "http://exemple.invalide/video.mp4"
    a, created_a = m.add_download_ex(url, quality="1080p", force_video=True,
                                     start_immediately=False)
    b, created_b = m.add_download_ex(url, quality="1080p (Full HD)", force_video=True,
                                     start_immediately=False)
    assert created_a and not created_b and a is b, (created_a, created_b)
    _, created_c = m.add_download_ex(url, quality="720p", force_video=True,
                                     start_immediately=False)
    assert created_c                    # une autre qualité = un autre téléchargement
    # audio vs vidéo restent distincts
    _, created_d = m.add_download_ex(url, quality="1080p", extract_audio=True,
                                     force_video=True, start_immediately=False)
    assert created_d
    # un HTTP « simple » reste un seul fichier, quelle que soit la qualité
    h1, _ = m.add_download_ex("http://exemple.invalide/fichier.bin", quality="1080p",
                              start_immediately=False)
    h2, created_h2 = m.add_download_ex("http://exemple.invalide/fichier.bin",
                                       quality="720p", start_immediately=False)
    assert h1 is h2 and not created_h2


# ── M1 — l'historique effacé ne doit pas ressusciter ────────────

def test_historique_efface_ne_revient_pas_apres_redemarrage():
    _clean_history()
    HISTORY_FILE.write_text(json.dumps([ENTRY]), encoding="utf-8")

    db = DownloadDatabase()
    assert len(db.load_history()) == 1                     # migration
    assert not HISTORY_FILE.exists()                       # fichier archivé
    assert _LEGACY_ARCHIVE.exists()
    db.clear_history()
    assert db.load_history() == []
    db.close()

    db2 = DownloadDatabase()                               # « redémarrage »
    assert db2.load_history() == [], "l'historique effacé est revenu"
    db2.close()


def test_migration_archive_aussi_quand_la_base_est_deja_peuplee():
    _clean_history()
    db = DownloadDatabase()
    db.append_history(ENTRY)
    db.close()
    HISTORY_FILE.write_text(json.dumps([ENTRY]), encoding="utf-8")   # reliquat
    db2 = DownloadDatabase()
    assert len(db2.load_history()) == 1                    # pas de doublon
    assert not HISTORY_FILE.exists()
    db2.close()


# ── M2 — historique complet, recherche indexée, export total ────

def test_recherche_paginee_et_comptage():
    _clean_history()
    db = DownloadDatabase()
    for i in range(700):
        db.append_history({**ENTRY, "timestamp": f"t{i}", "filename": f"f{i}.bin",
                           "url": f"http://x/{i}", "size": i,
                           "category": "Video" if i % 2 else "Music",
                           "type": "HTTP" if i % 3 else "VIDEO"})
    assert db.count_history() == 700
    page = db.search_history(limit=100)
    assert len(page) == 100 and "id" in page[0]
    assert db.count_history(type_filter="video") == 234      # insensible à la casse
    assert db.count_history(category="Video") == 350
    assert db.count_history(query="f699") == 1
    first = page[0]
    db.delete_history(entry_id=first["id"])
    assert db.count_history() == 699
    db.close()


def test_recherche_sql_depuis_le_gestionnaire():
    _clean_history()
    m = _mgr()
    for i in range(5):
        m.db.append_history({**ENTRY, "timestamp": f"g{i}", "filename": f"rapport{i}.pdf"})
    assert m.history_count() == 5
    assert [h["filename"] for h in m.search_history(query="rapport3")] == ["rapport3.pdf"]
    assert m.history_count(type_filter="FTP") == 0


def test_export_csv_contient_tout_l_historique():
    """L'export ne doit plus être plafonné au cache mémoire (1 000)."""
    _clean_history()
    m = _mgr()
    for i in range(620):
        m.db.append_history({**ENTRY, "timestamp": f"e{i}", "filename": f"e{i}.bin",
                             "url": f"http://x/{i}", "size": i})
    out = os.path.join(DL, "historique.csv")
    assert m.export_history_csv(out)
    rows = list(csv.DictReader(open(out, encoding="utf-8-sig")))
    assert len(rows) == 620, len(rows)


# ── m8 — injection de formule CSV ───────────────────────────────

def test_injection_de_formule_csv_neutralisee():
    assert csv_safe("=cmd|calc") == "'=cmd|calc"
    assert csv_safe("+1") == "'+1" and csv_safe("@x") == "'@x" and csv_safe("-2") == "'-2"
    assert csv_safe("rapport.pdf") == "rapport.pdf"
    assert csv_safe(12) == "12"

    _clean_history()
    m = _mgr()
    m.db.append_history({**ENTRY, "filename": "=cmd|calc.xls"})
    out = os.path.join(DL, "injection.csv")
    assert m.export_history_csv(out)
    text = open(out, encoding="utf-8-sig").read()
    row = list(csv.DictReader(text.splitlines()))[0]
    assert row["filename"].startswith("'="), row["filename"]
    assert "\n=cmd" not in text


# ── m5 — spécification de playlist tolérante ────────────────────

def test_playlist_items_tolere_les_espaces():
    assert normalize_playlist_items(" 1-3 , 5 ,9-11 ") == "1-3,5,9-11"
    assert validate_playlist_items("1-3, 5")
    assert validate_playlist_items("") and validate_playlist_items("   ")
    for bad in ("9-3", "0", "1-", "abc", "1,,2"):
        assert not validate_playlist_items(bad), bad

    e = VideoEngine(ConfigManager())
    it = DownloadItem(url="http://x", download_type=DownloadType.VIDEO,
                      is_playlist=True, playlist_items="1-3, 5",
                      save_dir=tempfile.mkdtemp(dir=DL))
    assert e._build_opts(it)["playlist_items"] == "1-3,5"


# ── m2/m3 — libellé et nom provisoire ──────────────────────────

def test_libelle_extracting_parle_de_preparation():
    assert DownloadStatus.EXTRACTING.display_name() == "Préparation…"


def test_nom_provisoire_remplace_apres_echec():
    m = _mgr()
    it, created = m.add_download_ex("http://exemple.invalide/chemin/ma_video",
                                    force_video=True, start_immediately=False)
    assert created and it.filename == PLACEHOLDER_FILENAME
    m._on_status_change(it.id, DownloadStatus.FAILED)
    assert it.filename != PLACEHOLDER_FILENAME
    assert os.path.basename(it.save_path) == it.filename


# ── m7/m9 — secrets : pas de perte silencieuse, chiffrement mémoïsé ─

def test_secrets_chiffres_et_memoises():
    import importlib.util
    if importlib.util.find_spec("cryptography") is None:
        return                                    # environnement sans cryptography
    d = {"ftp_password": "s3cret", "headers": {"Authorization": "Basic abc"}}
    a, b = protect_item_dict(d), protect_item_dict(d)
    assert a == b, "le chiffrement doit être mémoïsé (même jeton)"
    assert a["ftp_password"].startswith("enc:") and "s3cret" not in a["ftp_password"]
    back = reveal_item_dict(a)
    assert back["ftp_password"] == "s3cret"
    assert back["headers"]["Authorization"] == "Basic abc"


# ── m12 — spoofing par caractères invisibles ────────────────────

def test_nom_de_fichier_sans_caracteres_invisibles():
    from utils import clean_filename
    assert clean_filename("photo\u202egnp.exe") == "photognp.exe"
    assert clean_filename("a\u200bb.txt") == "ab.txt"
    assert clean_filename("\u202eexe.txt") == "exe.txt"
    assert clean_filename("..") == "fichier"
    assert clean_filename("rapport final.pdf") == "rapport final.pdf"


# ── M6 — hygiène de l'archive ───────────────────────────────────

def test_pycache_non_versionne_et_gitignore_present():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert os.path.exists(os.path.join(root, ".gitignore"))
    tracked = subprocess.run(["git", "ls-files"], capture_output=True,
                             text=True, cwd=root)
    if tracked.returncode != 0:
        return                                     # pas un dépôt git : on saute
    assert "__pycache__" not in tracked.stdout


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    try:
        rc = run_tests(tests)
    finally:
        _shutdown_all()
    sys.exit(rc)
