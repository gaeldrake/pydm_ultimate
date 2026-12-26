"""Lance toutes les suites, chacune dans son processus.

Usage :
    python tests/run_all.py            # tout
    python tests/run_all.py manager    # seulement les suites dont le nom contient "manager"

Dépendances : voir requirements-dev.txt (pyftpdlib, asyncssh) + FFmpeg système.
Sous Linux sans écran : QT_QPA_PLATFORM=offscreen (déjà forcé pour la suite GUI).
"""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SUITES = [
    "test_http_engine",   # moteur HTTP multi-segments
    "test_ftp_engine",    # moteurs FTP / SFTP (serveurs locaux)
    "test_video_engine",  # options yt-dlp
    "test_manager",       # gestionnaire + persistance
    "test_extra",         # configuration, migration, utilitaires
    "test_links",         # file de liens / interception
    "test_services",      # cache, dashboard web, interception
    "test_stress",        # charge
    "test_regressions",   # non-régression des correctifs (AUDIT.md)
    "test_gui",           # interface PySide6 (offscreen)
]

SUMMARY = re.compile(r"(?P<ok>\d+)/(?P<total>\d+)\s+OK")


def _run(suite: str) -> tuple:
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    # FFmpeg peut être installé dans le venv (imageio-ffmpeg, .venv/bin/ffmpeg) :
    # on ajoute le dossier de l'interpréteur au PATH pour les suites vidéo.
    bindir = os.path.dirname(os.path.abspath(sys.executable))
    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-u", os.path.join(HERE, suite + ".py")],
                           capture_output=True, text=True, timeout=900, cwd=ROOT, env=env)
    except subprocess.TimeoutExpired:
        return 1, "", "délai dépassé (900 s)", time.time() - t0
    return r.returncode, r.stdout or "", r.stderr or "", time.time() - t0


def main(argv) -> int:
    wanted = [s for s in SUITES if not argv or any(a in s for a in argv)]
    total = failed = 0
    lines = []
    for suite in wanted:
        rc, out, err, dt = _run(suite)
        found = SUMMARY.findall(out)
        summary = f"{found[-1][0]}/{found[-1][1]}" if found else "?"
        if rc == 0:
            total += int(found[-1][1]) if found else 0
            lines.append(f"  OK     {suite:18s} {summary:>7s}   {dt:5.1f}s")
        else:
            failed += 1
            total += int(found[-1][1]) if found else 0
            lines.append(f"  ÉCHEC  {suite:18s} {summary:>7s}   {dt:5.1f}s")
            detail = [l for l in out.splitlines()
                      if "FAIL" in l or "assert" in l.lower() or "Error" in l]
            if not detail and err.strip():
                detail = err.strip().splitlines()[-12:]
            if "ModuleNotFoundError" in (out + err):
                detail.append("  → dépendance de test manquante : "
                              "pip install -r requirements-dev.txt")
            lines.append("\n".join("         " + l for l in detail[-15:]))
    print("\n".join(lines))
    ok = len(wanted) - failed
    print(f"\n{ok}/{len(wanted)} suites OK — {total} tests exécutés"
          f"{'' if not failed else f', {failed} suite(s) en échec'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
