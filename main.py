#!/usr/bin/env python3
"""
PyDM Ultimate v4.2 — Entry Point

Boot sequence:
  Stage 0  bootstrap logger (stdlib only — visible even before anything installs)
  Stage 1  constants (stdlib only — no PySide6 import)
  Stage 2  rotating file logging
  Stage 3  PySide6 presence check (installation only if PYDM_AUTO_INSTALL=1)
  Stage 4  QApplication creation (with correct app metadata)
  Stage 5  dependency check (installation only if PYDM_AUTO_INSTALL=1)
  Stage 6  crash handler (sys.excepthook)
  Stage 7  external tools check (ffmpeg / deno / aria2c)
  Stage 8  single-instance lock
  Stage 9  config + theme
  Stage 10 MainWindow + event loop
"""

import logging
import logging.handlers
import os
import platform
import sys
import traceback


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 0 — bootstrap logger (stdlib only)
# ═══════════════════════════════════════════════════════════════════════════

_bootstrap_logger = logging.getLogger("PyDM.Bootstrap")
_bootstrap_logger.setLevel(logging.INFO)
_bootstrap_handler = logging.StreamHandler(sys.stderr) if sys.stderr else logging.NullHandler()
_bootstrap_handler.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
))
_bootstrap_logger.addHandler(_bootstrap_handler)

# Objets devant survivre à main() (verrou d'instance, etc.)
_APP_LOCKS = []


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 1 — constants (stdlib only)
# ═══════════════════════════════════════════════════════════════════════════

try:
    from constants import LOG_DIR, APP_DIR, APP_NAME, APP_VERSION
except Exception as e:
    _bootstrap_logger.critical(f"Cannot import constants: {e}")
    _bootstrap_logger.debug(traceback.format_exc())
    sys.exit(1)


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 2 — rotating file logging
# ═══════════════════════════════════════════════════════════════════════════

def _setup_logging() -> None:
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    # Rotating file: 5 MB × 3 backups
    try:
        fh = logging.handlers.RotatingFileHandler(
            LOG_DIR / "pydm.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except Exception as e:
        _bootstrap_logger.warning(f"Cannot open log file: {e}")

    # Console (may not exist under pythonw / .pyw)
    if sys.stderr is not None:
        ch = logging.StreamHandler(sys.stderr)
        ch.setFormatter(fmt)
        root.addHandler(ch)


_setup_logging()
logger = logging.getLogger("PyDM_Ultimate")


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 3 — PySide6 install
# ═══════════════════════════════════════════════════════════════════════════

# Installation automatique : DÉSACTIVÉE par défaut. Modifier l'environnement
# Python d'un utilisateur depuis l'application (réseau, PEP 668, versions qui
# bougent) est une mauvaise pratique ; c'est un choix explicite.
AUTO_INSTALL = os.environ.get("PYDM_AUTO_INSTALL") == "1"
INSTALL_HINT = (
    "Installez les dépendances puis relancez :\n"
    "  python -m pip install -r requirements.txt\n"
    "(ou activez l'installation automatique : PYDM_AUTO_INSTALL=1)"
)


def _pip_install(packages):
    import subprocess
    return subprocess.run([sys.executable, "-m", "pip", "install", "-U", *packages],
                          capture_output=True, text=True)


def _ensure_pyside6() -> None:
    """PySide6 est indispensable pour afficher quoi que ce soit."""
    try:
        import PySide6
        logger.debug("PySide6 %s détecté", PySide6.__version__)
        return
    except ImportError:
        pass

    if AUTO_INSTALL:
        logger.info("PySide6 absent — installation (PYDM_AUTO_INSTALL=1)…")
        try:
            r = _pip_install(["PySide6"])
        except Exception as e:                       # pragma: no cover
            r = None
            logger.critical(f"PySide6 install error: {e}")
        if r is not None and r.returncode == 0:
            logger.info("PySide6 installed successfully")
            return
        logger.critical("PySide6 installation failed:")
        logger.critical(((r.stderr or r.stdout) if r else "(no output)")[-2000:])
        sys.exit(1)

    sys.stderr.write("PySide6 est requis mais introuvable.\n" + INSTALL_HINT + "\n")
    sys.exit(1)


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 5 — dependency check
# ═══════════════════════════════════════════════════════════════════════════

_REQUIRED_DEPS = {       # module importable → paquet pip (l'appli ne peut pas tourner sans)
    "aiohttp": "aiohttp", "aioftp": "aioftp", "paramiko": "paramiko",
    "flask": "flask", "fastapi": "fastapi", "uvicorn": "uvicorn",
    "yt_dlp": "yt-dlp[default]",
}
_OPTIONAL_DEPS = {       # fonctionnalités dégradées si absents (jamais bloquant)
    "cryptography": "cryptography",   # chiffrement des mots de passe mémorisés
    "mutagen": "mutagen",             # miniatures intégrées aux fichiers audio
    "PIL": "Pillow",                  # icônes de l'extension navigateur
}


def _missing(mods: dict) -> list:
    import importlib.util
    return [pip for mod, pip in mods.items() if importlib.util.find_spec(mod) is None]


def _dependency_error(app, missing) -> None:
    msg = ("Composants requis introuvables : " + ", ".join(missing) + "\n\n" + INSTALL_HINT)
    logger.critical(msg.replace("\n", " "))
    try:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.critical(None, "Dépendances manquantes", msg)
    except Exception:
        sys.stderr.write(msg + "\n")
    sys.exit(1)


def _ensure_dependencies(app) -> None:
    """Vérifie les dépendances Python. N'installe QUE si PYDM_AUTO_INSTALL=1.

    Les optionnelles n'arrêtent jamais l'application : elles sont signalées.
    """
    missing_req = _missing(_REQUIRED_DEPS)
    missing_opt = _missing(_OPTIONAL_DEPS)

    if not missing_req and not missing_opt:
        return

    if AUTO_INSTALL and (missing_req or missing_opt):
        from PySide6.QtWidgets import QProgressDialog
        dlg = QProgressDialog("Installation des composants Python manquants…", None, 0, 0)
        dlg.setWindowTitle("Configuration")
        dlg.setCancelButton(None)
        dlg.setMinimumDuration(0)
        dlg.show()
        app.processEvents()
        try:
            if missing_req:
                logger.info("Installation des dépendances requises : %s", ", ".join(missing_req))
                r = _pip_install(missing_req)
                if r.returncode != 0:
                    err = (r.stderr or r.stdout or "")[-800:]
                    logger.critical("Échec de l'installation:\n%s", err)
                    dlg.close()
                    _dependency_error(app, missing_req)
            if missing_opt:
                logger.info("Installation des composants optionnels : %s", ", ".join(missing_opt))
                r = _pip_install(missing_opt)
                if r.returncode != 0:
                    logger.warning("Composants optionnels non installés (%s) — fonctions réduites",
                                   ", ".join(missing_opt))
        finally:
            dlg.close()
        missing_req = _missing(_REQUIRED_DEPS)
        missing_opt = _missing(_OPTIONAL_DEPS)

    if missing_req:
        _dependency_error(app, missing_req)
    if missing_opt:
        logger.warning("Composants optionnels absents (%s) — fonctions réduites : "
                       "identifiants non mémorisés / miniatures non intégrées.\n%s",
                       ", ".join(missing_opt), INSTALL_HINT)


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 6 — crash handler
# ═══════════════════════════════════════════════════════════════════════════

def _install_excepthook() -> None:
    import threading
    import time
    last = {"t": 0.0}

    def _hook(exc_type, exc_value, exc_tb):
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Exception non gérée:\n%s", msg)
        if time.time() - last["t"] < 5:            # pas de rafale de boîtes de dialogue
            return
        last["t"] = time.time()
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(
                None, "Erreur inattendue",
                f"Une erreur inattendue s'est produite :\n\n{exc_value}\n\n"
                f"Détails dans : {LOG_DIR / 'pydm.log'}")
        except Exception:
            pass

    sys.excepthook = _hook
    threading.excepthook = lambda a: logger.critical(
        "Exception dans le thread %s: %s", getattr(a.thread, "name", "?"), a.exc_value,
        exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 7 — external tools check
# ═══════════════════════════════════════════════════════════════════════════

def _check_external_tools() -> dict:
    import shutil
    return {
        "ffmpeg":  bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
        "deno":    bool(shutil.which("deno")),
        "aria2c":  bool(shutil.which("aria2c")),
    }


def _report_missing_tools(tools: dict) -> None:
    missing = [k for k, v in tools.items() if not v]
    if not missing:
        logger.info("External tools: all present")
        return

    logger.warning("Missing external tools: %s", ", ".join(missing))
    hints = {
        "ffmpeg":  "winget install Gyan.FFmpeg" if sys.platform == "win32"
                   else "brew install ffmpeg"   if sys.platform == "darwin"
                   else "sudo apt install ffmpeg",
        "ffprobe": "(bundled with ffmpeg)",
        "deno":    "winget install DenoLand.Deno" if sys.platform == "win32"
                   else "brew install deno"       if sys.platform == "darwin"
                   else "curl -fsSL https://deno.land/install.sh | sh",
        "aria2c":  "winget install aria2.aria2" if sys.platform == "win32"
                   else "brew install aria2"        if sys.platform == "darwin"
                   else "sudo apt install aria2",
    }
    for tool in missing:
        logger.warning("  %s: %s", tool, hints.get(tool, "install manually"))

    if "ffmpeg" in missing:
        logger.warning(
            "  ffmpeg is required for merging video+audio and audio extraction. "
            "Downloads of separated streams will fail without it."
        )


# ═══════════════════════════════════════════════════════════════════════════
#  Stage 8 — single instance lock
# ═══════════════════════════════════════════════════════════════════════════

def _acquire_single_instance_lock(app):
    """
    Prevents two instances of PyDM from running simultaneously.

    Necessary because the app:
      • binds TCP ports (9876, 8080)
      • opens the SQLite history DB
      • rewrites queue.json / downloads.json / settings.json on every change
    Concurrent access corrupts these.
    """
    from PySide6.QtCore import QLockFile
    lock = QLockFile(str(APP_DIR / "pydm.lock"))
    lock.setStaleLockTime(0)  # jamais « périmé » tant que le processus vit (Qt détecte un PID mort)
    if not lock.tryLock(100):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(
            None, "PyDM Ultimate",
            "PyDM Ultimate is already running.\n\n"
            "Only one instance can run at a time "
            "(to avoid port and database conflicts)."
        )
        sys.exit(0)
    return lock


# ═══════════════════════════════════════════════════════════════════════════
#  main
# ═══════════════════════════════════════════════════════════════════════════

def main() -> None:
    logger.info("=" * 70)
    logger.info("%s v%s — Starting", APP_NAME, APP_VERSION)
    logger.info("Platform: %s %s", platform.system(), platform.release())
    logger.info("Python:   %s", sys.version.split()[0])
    logger.info("App data: %s", APP_DIR)
    logger.info("Engines:  HTTP multi-segment, FTP, SFTP, Video (yt-dlp)")
    logger.info("=" * 70)

    # ── 3. PySide6 ────────────────────────────────────────────────────────
    _ensure_pyside6()

    # ── 4. QApplication (meta set BEFORE instantiation) ───────────────────
    from PySide6.QtWidgets import QApplication

    QApplication.setApplicationName(APP_NAME)
    QApplication.setOrganizationName("PyDM")
    QApplication.setApplicationVersion(APP_VERSION)

    app = QApplication(sys.argv)

    # Required for tray mode: closing MainWindow must NOT quit the app.
    # _on_exit() / closeEvent() call QApplication.quit() explicitly.
    app.setQuitOnLastWindowClosed(False)

    # ── 5. dépendances Python (le dialogue a besoin de QApplication) ──────
    _ensure_dependencies(app)

    # ── 6. crash handler ──────────────────────────────────────────────────
    _install_excepthook()

    # ── 7. external tools ─────────────────────────────────────────────────
    tools = _check_external_tools()
    _report_missing_tools(tools)

    # ── 8. single instance lock ───────────────────────────────────────────
    # Conservé vivant jusqu'à la fin du processus (le QLockFile doit survivre).
    _APP_LOCKS.append(_acquire_single_instance_lock(app))

    # ── 9. config + theme ─────────────────────────────────────────────────
    from config import ConfigManager
    import theme as theme_mod

    config = ConfigManager()
    initial_theme = config.get("theme", theme_mod.DEFAULT_THEME)
    theme_mod.CURRENT_THEME = initial_theme
    family = theme_mod.load_fonts()          # Inter si présente, sinon repli
    app.setStyleSheet(theme_mod.build_stylesheet(initial_theme))
    app.setFont(theme_mod.app_font())
    theme_mod.write_stylesheet()             # style.qss toujours à jour
    logger.info("Theme loaded: %s (fonte: %s)", initial_theme, family)

    # ── 10. MainWindow ────────────────────────────────────────────────────
    from ui.main_window import MainWindow
    win = MainWindow(config)
    if not tools.get("ffmpeg"):
        win.statusBar().showMessage(
            "FFmpeg introuvable — fusion vidéo+audio et conversion audio "
            "indisponibles (installez FFmpeg puis relancez).", 15000)

    # Safety net: if the app quits via OS shutdown, tray "Quit", or any path
    # that doesn't go through MainWindow._on_exit(), flush state & stop
    # services cleanly. MainWindow._shutdown() is idempotent.
    def _on_about_to_quit():
        try:
            win._shutdown()
        except Exception as e:
            logger.error("Shutdown error during aboutToQuit: %s", e)

    app.aboutToQuit.connect(_on_about_to_quit)

    # Ctrl+C / kill / arrêt système → fermeture propre (téléchargements mis en pause et sauvegardés)
    import signal
    from PySide6.QtCore import QTimer
    for _sig in (signal.SIGINT, getattr(signal, "SIGTERM", None)):
        if _sig is not None:
            signal.signal(_sig, lambda *_: app.quit())
    _sig_timer = QTimer()                 # laisse Python traiter les signaux pendant la boucle Qt
    _sig_timer.timeout.connect(lambda: None)
    _sig_timer.start(300)

    win.show()
    logger.info("Event loop started")

    rc = app.exec()
    logger.info("Event loop exited (code %s)", rc)
    sys.exit(rc)


if __name__ == "__main__":
    main()