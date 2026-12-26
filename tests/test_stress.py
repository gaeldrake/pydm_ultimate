"""Chaos : pauses / reprises / suppressions aléatoires pendant 30 téléchargements."""
import asyncio, hashlib, os, random, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_stress_"); os.environ["HOME"] = HOME; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from aiohttp import web
from PySide6.QtCore import QCoreApplication
APP = QCoreApplication.instance() or QCoreApplication([])
from config import ConfigManager
from constants import TEMP_DIR
from managers.download_manager import DownloadManager
from models import DownloadStatus as S

DATA = os.urandom(1_200_000); SHA = hashlib.sha256(DATA).hexdigest()
async def blob(req):
    rng = req.headers.get("Range"); start, end, status = 0, len(DATA) - 1, 200
    h = {"Accept-Ranges": "bytes"}
    if rng:
        a, b = rng.split("=")[1].split("-"); start = int(a); end = int(b) if b else end; status = 206
        h["Content-Range"] = f"bytes {start}-{end}/{len(DATA)}"
    h["Content-Length"] = str(end - start + 1)
    r = web.StreamResponse(status=status, headers=h); await r.prepare(req)
    if req.method == "HEAD": return r
    pos = start
    try:
        while pos <= end:
            n = min(40000, end - pos + 1); await r.write(DATA[pos:pos+n]); pos += n; await asyncio.sleep(0.01)
    except Exception: pass
    return r
def serve():
    app = web.Application(); app.router.add_route("*", "/b", blob); ready = threading.Event()
    def run():
        loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop); r = web.AppRunner(app); loop.run_until_complete(r.setup())
        loop.run_until_complete(web.TCPSite(r, "127.0.0.1", 18970).start()); ready.set(); loop.run_forever()
    threading.Thread(target=run, daemon=True).start(); assert ready.wait(10)
serve()
def pump(t):
    end = time.time() + t
    while time.time() < end: APP.processEvents(); time.sleep(0.02)

def test_chaos_30_downloads():
    random.seed(7)
    c = ConfigManager(); c.update({"download_directory": tempfile.mkdtemp(), "max_concurrent_downloads": 5, "retry_attempts": 2,
                                   "auto_retry_delay": 1, "speed_limit_enabled": False, "auto_categorize": False})
    m = DownloadManager(c); items = [m.add_download(f"http://127.0.0.1:18970/b?n={i}", filename=f"f{i}.bin") for i in range(30)]
    t0 = time.time(); removed = set()
    while time.time() - t0 < 25:
        pump(0.15)
        it = random.choice(items)
        if it.id in removed: continue
        act = random.random()
        if act < 0.35: m.pause_download(it.id)
        elif act < 0.7: m.resume_download(it.id)
        elif act < 0.76 and len(removed) < 5: m.remove_download(it.id); removed.add(it.id)
        elif act < 0.8: m.pause_all()
        elif act < 0.85: m.resume_all()
        active = sum(1 for d in m.downloads if d.is_active)
        assert active <= 5, f"concurrence dépassée: {active}"
    m.resume_all(); live = [d for d in items if d.id not in removed]
    t1 = time.time()
    while time.time() - t1 < 60 and not all(d.status == S.COMPLETED for d in live):
        pump(0.2); m.resume_all()
    bad = [(d.filename, d.status.name, d.error_message) for d in live if d.status != S.COMPLETED]
    assert not bad, bad
    for d in live:
        assert hashlib.sha256(open(d.save_path, "rb").read()).hexdigest() == SHA, d.filename
    pump(1.0)
    assert not [f for f in m._futures.values() if not f.done()], "futures zombies"
    leftovers = [x for x in os.listdir(str(TEMP_DIR))]
    assert not leftovers, f"dossiers temporaires non nettoyés: {leftovers}"
    names = [os.path.basename(d.save_path) for d in live]; assert len(set(names)) == len(names)
    hist = len(m.db.load_history()); assert len(live) <= hist <= 30, (hist, len(live))   # un terminé retiré de la liste reste dans l'historique
    m.shutdown()

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    sys.exit(run_tests(tests))
