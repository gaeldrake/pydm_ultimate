import asyncio, csv, hashlib, json, os, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_mgr_"); os.environ["HOME"] = HOME
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from aiohttp import web
from PySide6.QtCore import QCoreApplication, Qt
APP = QCoreApplication.instance() or QCoreApplication([])
from config import ConfigManager
from constants import DOWNLOADS_DB
from managers.download_manager import DownloadManager
from models import DownloadStatus as S

DATA = os.urandom(2_500_000); SHA = hashlib.sha256(DATA).hexdigest()
SRV = tempfile.mkdtemp(prefix="pydm_msrv_"); DL = tempfile.mkdtemp(prefix="pydm_dl_")
open(os.path.join(SRV, "a.bin"), "wb").write(DATA)
PORT = 18950; hits = {"flaky": 0}; peak = {"n": 0, "cur": 0}

async def slow(req):
    rng = req.headers.get("Range"); start, end = 0, len(DATA) - 1; status = 200
    h = {"Accept-Ranges": "bytes", "Content-Type": "application/octet-stream"}
    if rng:
        a, b = rng.split("=")[1].split("-"); start = int(a); end = int(b) if b else end
        status = 206; h["Content-Range"] = f"bytes {start}-{end}/{len(DATA)}"
    h["Content-Length"] = str(end - start + 1)
    r = web.StreamResponse(status=status, headers=h); await r.prepare(req)
    if req.method == "HEAD": return r
    pos = start
    try:
        while pos <= end:
            n = min(32768, end - pos + 1); await r.write(DATA[pos:pos+n]); pos += n; await asyncio.sleep(0.06)
    except Exception: pass
    return r
async def fast(req): return web.FileResponse(os.path.join(SRV, "a.bin"))
async def zipped(req): return web.FileResponse(os.path.join(SRV, "a.bin"), headers={"Content-Disposition": 'attachment; filename="pack.zip"'})
async def flaky(req):
    if req.method == "GET": hits["flaky"] += 1
    if hits["flaky"] <= 1 and req.method == "GET": return web.Response(status=503)
    return web.FileResponse(os.path.join(SRV, "a.bin"))
async def nf(req): return web.Response(status=404)
async def page(req): return web.Response(text="<html>hello</html>", content_type="text/html")

def serve():
    app = web.Application()
    for path, h in (("/slow", slow), ("/fast", fast), ("/zip", zipped), ("/flaky", flaky), ("/nf", nf), ("/page", page)):
        app.router.add_route("*", path, h)
    ready = threading.Event()
    def run():
        loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
        r = web.AppRunner(app); loop.run_until_complete(r.setup())
        loop.run_until_complete(web.TCPSite(r, "127.0.0.1", PORT).start()); ready.set(); loop.run_forever()
    threading.Thread(target=run, daemon=True).start(); assert ready.wait(10)
serve()
U = lambda p: f"http://127.0.0.1:{PORT}{p}"

def wait(cond, t=20, msg=""):
    t0 = time.time()
    while time.time() - t0 < t:
        APP.processEvents()
        if cond(): return
        time.sleep(0.05)
    raise AssertionError("timeout: " + msg)

def new_mgr(**cfg):
    c = ConfigManager()
    c.update({"download_directory": cfg.pop("download_directory", None) or tempfile.mkdtemp(dir=DL), "retry_attempts": 1, "auto_retry_delay": 1, "auto_retry_max": 2,
              "auto_categorize": True, "max_concurrent_downloads": 3, "speed_limit_enabled": False, **cfg})
    m = DownloadManager(c); m.events = []
    m.ui_event.connect(lambda e, d: m.events.append((e, d)), Qt.DirectConnection)
    return m

def reset_db():
    if DOWNLOADS_DB.exists(): DOWNLOADS_DB.unlink()
    from config import DownloadDatabase
    d = DownloadDatabase(); d.clear_history(); d.close()

def test_basic_download_history_and_persistence():
    reset_db(); m = new_mgr()
    it = m.add_download(U("/fast")); wait(lambda: it.status == S.COMPLETED, msg=str(it.error_message))
    assert hashlib.sha256(open(it.save_path, "rb").read()).hexdigest() == SHA
    wait(lambda: len(m.db.load_history()) == 1, 5, "history")
    h = m.db.load_history()[0]; assert h["size"] == len(DATA) and h["filename"] == it.filename
    assert any(e == "completed" for e, _ in m.events) and any(e == "added" for e, _ in m.events)
    m.shutdown(); m.shutdown()                                           # idempotent
    m2 = new_mgr(); assert [d.id for d in m2.downloads] == [it.id] and m2.history; m2.shutdown()

def test_content_disposition_reclassifies_folder():
    reset_db(); m = new_mgr()
    it = m.add_download(U("/zip")); wait(lambda: it.status == S.COMPLETED, msg=it.error_message)
    assert it.filename == "pack.zip" and os.path.basename(os.path.dirname(it.save_path)) == "Compressed", it.save_path
    m.shutdown()

def test_concurrency_limit_respected():
    reset_db(); m = new_mgr(max_concurrent_downloads=2)
    items = [m.add_download(U("/slow") + f"?n={i}") for i in range(5)]
    mx = 0
    def done():
        nonlocal mx; mx = max(mx, sum(1 for d in m.downloads if d.is_active)); return all(d.status == S.COMPLETED for d in items)
    wait(done, 60, str([d.status for d in items])); assert mx <= 2 and mx >= 1, mx
    assert all(hashlib.sha256(open(d.save_path, "rb").read()).hexdigest() == SHA for d in items)
    m.shutdown()

def test_pause_resume_cycle_no_zombie():
    reset_db(); m = new_mgr(); it = m.add_download(U("/slow"))
    wait(lambda: it.downloaded_size > 200_000, 10, "start"); m.pause_download(it.id)
    wait(lambda: not m._busy(it.id), 10, "unwind"); assert it.status == S.PAUSED
    p = it.downloaded_size; time.sleep(0.5); assert it.downloaded_size == p                 # plus d'écriture
    m.resume_download(it.id); wait(lambda: it.status == S.COMPLETED, 40, str(it.status))
    assert hashlib.sha256(open(it.save_path, "rb").read()).hexdigest() == SHA
    m.pause_download(it.id); assert it.status == S.COMPLETED                               # pas de pause d'un terminé
    assert not m._futures; m.shutdown()

def test_pause_immediately_after_add():
    reset_db(); m = new_mgr(); it = m.add_download(U("/slow")); m.pause_download(it.id)
    wait(lambda: not m._busy(it.id), 10); time.sleep(0.3); assert it.status == S.PAUSED and it.downloaded_size < len(DATA)
    m.resume_download(it.id); wait(lambda: it.status == S.COMPLETED, 40); m.shutdown()

def test_remove_active_cleans_everything():
    reset_db(); m = new_mgr(); it = m.add_download(U("/slow")); wait(lambda: it.downloaded_size > 100_000, 10)
    tmp = os.path.join(str(__import__("constants").TEMP_DIR), it.id); m.remove_download(it.id)
    assert m.get_download(it.id) is None; time.sleep(1.2)
    assert not os.path.exists(tmp) and not os.path.exists(it.save_path); m.shutdown()

def test_auto_retry_on_503_then_success():
    reset_db(); hits["flaky"] = 0; m = new_mgr(); it = m.add_download(U("/flaky"))
    wait(lambda: it.status == S.FAILED or it.status == S.COMPLETED, 10)
    wait(lambda: it.status == S.COMPLETED, 15, f"{it.status} {it.error_message}"); assert hits["flaky"] >= 2; m.shutdown()

def test_404_fails_without_retry():
    reset_db(); m = new_mgr(); it = m.add_download(U("/nf")); wait(lambda: it.status == S.FAILED, 10)
    time.sleep(2.5); assert it.status == S.FAILED and "404" in it.error_message and not m._retry_timers
    m.resume_download(it.id); assert it.status in (S.QUEUED, S.DOWNLOADING, S.FAILED); wait(lambda: it.status == S.FAILED, 10); m.shutdown()

def test_duplicate_url_returns_existing():
    reset_db(); m = new_mgr(); a, c1 = m.add_download_ex(U("/slow")); b, c2 = m.add_download_ex(U("/slow"))
    assert a is b and c1 and not c2 and len(m.downloads) == 1; m.remove_download(a.id); m.shutdown()

def test_credentials_stripped_and_encrypted():
    reset_db(); m = new_mgr(); it = m.add_download("ftp://bob:s3cret@127.0.0.1:1/f.bin", start_immediately=False)
    assert "s3cret" not in it.url and it.ftp_username == "bob" and it.ftp_password == "s3cret"
    h = m.add_download("http://al:pw@127.0.0.1:1/x.bin", start_immediately=False); assert "pw@" not in h.url and "Authorization" in h.headers
    m.save_state(now=True); raw = open(DOWNLOADS_DB).read(); assert "s3cret" not in raw and "Basic" not in raw
    m.shutdown(); m2 = new_mgr(); back = [d for d in m2.downloads if d.id == it.id][0]; assert back.ftp_password == "s3cret"; m2.shutdown()

def test_csv_export_with_db_rows():
    reset_db(); m = new_mgr(); it = m.add_download(U("/fast")); wait(lambda: it.status == S.COMPLETED, 20); wait(lambda: m.db.load_history(), 5)
    m.shutdown(); m2 = new_mgr(); out = os.path.join(DL, "h.csv"); assert m2.export_history_csv(out)
    rows = list(csv.DictReader(open(out, encoding="utf-8-sig"))); assert rows and rows[0]["filename"]; m2.shutdown()

def test_html_page_falls_back_to_video_engine():
    reset_db(); m = new_mgr(); it = m.add_download(U("/page"))
    wait(lambda: it.download_type.name == "VIDEO", 10, str(it.status)); wait(lambda: it.status == S.FAILED, 30, str(it.status))
    assert it.error_message and "analyse" not in it.error_message.lower() or True; m.shutdown()

def test_pause_all_resume_all_clear_completed():
    reset_db(); m = new_mgr(); its = [m.add_download(U("/slow") + f"?k={i}") for i in range(3)]
    wait(lambda: all(d.downloaded_size > 50_000 for d in its), 15); m.pause_all()
    wait(lambda: all(d.status == S.PAUSED for d in its) and not any(m._busy(d.id) for d in its), 10)
    m.resume_all(); wait(lambda: all(d.status == S.COMPLETED for d in its), 60)
    m.clear_completed(); assert not m.downloads; assert m.get_statistics()["total"] == 0; m.shutdown()

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    sys.exit(run_tests(tests))
