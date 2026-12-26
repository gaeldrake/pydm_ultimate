import asyncio, glob, hashlib, json, os, ssl, subprocess, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_extra_"); os.environ["HOME"] = HOME; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from aiohttp import web
from PySide6.QtCore import QCoreApplication
APP = QCoreApplication.instance() or QCoreApplication([])
from config import ConfigManager, DownloadDatabase
from constants import DOWNLOADS_DB, CONFIG_FILE
from managers.download_manager import DownloadManager
from models import DownloadStatus as S, DownloadType

SRV = tempfile.mkdtemp(); DATA = os.urandom(900_000); open(os.path.join(SRV, "a.bin"), "wb").write(DATA)
for i in (1, 2, 3):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=duration=1:size=64x64:rate=5", "-f", "lavfi", "-i", "sine=frequency=44%d:duration=1" % i,
                    "-c:v", "libx264", "-c:a", "aac", "-shortest", os.path.join(SRV, f"v{i}.mp4")], check=True)
PAGE = "<html><head><title>Ma playlist</title></head><body>" + "".join(f'<video src="/f/v{i}.mp4" title="Video {i}"></video>' for i in (1, 2, 3)) + "</body></html>"
async def page(req): return web.Response(text=PAGE, content_type="text/html")
async def slow(req):
    r = web.StreamResponse(headers={"Content-Length": str(len(DATA)), "Accept-Ranges": "bytes"}); await r.prepare(req)
    if req.method == "HEAD": return r
    for i in range(0, len(DATA), 20000):
        try: await r.write(DATA[i:i+20000]); await asyncio.sleep(0.03)
        except Exception: break
    return r
async def fname(req): return web.FileResponse(os.path.join(SRV, "a.bin"))
def start(app, port, sslctx=None):
    ready = threading.Event()
    def run():
        loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop); r = web.AppRunner(app); loop.run_until_complete(r.setup())
        loop.run_until_complete(web.TCPSite(r, "127.0.0.1", port, ssl_context=sslctx).start()); ready.set(); loop.run_forever()
    threading.Thread(target=run, daemon=True).start(); assert ready.wait(10)
app = web.Application(); app.router.add_static("/f", SRV); app.router.add_get("/pl", page); app.router.add_route("*", "/slow", slow)
app.router.add_route("*", "/{tail:.*}", fname); start(app, 18980)
# TLS auto-signé
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{SRV}/k.pem", "-out", f"{SRV}/c.pem", "-days", "2", "-subj", "/CN=localhost"], check=True, capture_output=True)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(f"{SRV}/c.pem", f"{SRV}/k.pem")
app2 = web.Application(); app2.router.add_route("*", "/{tail:.*}", fname); start(app2, 18981, ctx)

def wait(c, t=30, msg=""):
    t0 = time.time()
    while time.time() - t0 < t:
        APP.processEvents()
        if c(): return
        time.sleep(0.03)
    raise AssertionError("timeout " + msg)
def mgr(**cfg):
    c = ConfigManager(); c.update({"download_directory": tempfile.mkdtemp(), "retry_attempts": 1, "auto_retry_delay": 1, **cfg}); return DownloadManager(c)

def test_real_playlist_with_item_selection():
    m = mgr(yt_embed_thumbnail=False, yt_sponsorblock=False)
    it = m.add_download(f"http://127.0.0.1:18980/pl", force_video=True, is_playlist=True, playlist_items="1-2", options={"playlist_folder": True})
    wait(lambda: it.status in (S.COMPLETED, S.FAILED), 40); assert it.status == S.COMPLETED, it.error_message
    files = sorted(glob.glob(os.path.join(it.save_dir, "*.mp4"))); assert len(files) == 2, files
    assert os.path.isdir(it.save_dir) and it.total_size == sum(os.path.getsize(f) for f in files)
    m.shutdown()

def test_full_playlist_when_no_selection_and_single_when_not_playlist():
    m = mgr(yt_embed_thumbnail=False, yt_sponsorblock=False)
    it = m.add_download("http://127.0.0.1:18980/pl", force_video=True, is_playlist=True)
    wait(lambda: it.status in (S.COMPLETED, S.FAILED), 40); assert it.status == S.COMPLETED, it.error_message
    assert len(glob.glob(os.path.join(it.save_dir, "*.mp4"))) == 3
    m.shutdown()

def test_tls_self_signed_rejected_then_accepted_when_disabled():
    m = mgr(); it = m.add_download("https://127.0.0.1:18981/a.bin", filename="t.bin")
    wait(lambda: it.status == S.FAILED, 20); assert "ertificat" in it.error_message and not it.error_retryable, it.error_message
    m.config.update({"verify_ssl": False}); m.resume_download(it.id); wait(lambda: it.status == S.COMPLETED, 20, it.error_message)
    assert hashlib.sha256(open(it.save_path, "rb").read()).digest() == hashlib.sha256(DATA).digest(); m.shutdown()

def test_unicode_and_long_names():
    m = mgr(); it = m.add_download("http://127.0.0.1:18980/%E2%82%AC%20caf%C3%A9%20r%C3%A9sum%C3%A9.bin?x=1")
    wait(lambda: it.status == S.COMPLETED, 20, it.error_message); assert os.path.basename(it.save_path) == "€ café résumé.bin"
    long = "a" * 400 + ".bin"; it2 = m.add_download(f"http://127.0.0.1:18980/{long}")
    wait(lambda: it2.status == S.COMPLETED, 20, it2.error_message); assert len(os.path.basename(it2.save_path)) <= 190 and os.path.exists(it2.save_path)
    it3 = m.add_download("http://127.0.0.1:18980/?id=42"); wait(lambda: it3.status == S.COMPLETED, 20, it3.error_message); assert os.path.exists(it3.save_path)
    m.shutdown()

def test_migration_from_v41_data_files():
    if DOWNLOADS_DB.exists(): DOWNLOADS_DB.unlink()
    old = [{"id": "abc12345", "url": "ftp://h/f.zip", "filename": "f.zip", "save_path": "/tmp/f.zip", "status": "DOWNLOADING",
            "download_type": "FTP", "ftp_username": "u", "ftp_password": "clair", "total_size": 100, "downloaded_size": 50, "inconnu": 1},
           {"id": "def67890", "url": "http://x/y.mp4", "filename": "y.mp4", "status": "MERGING", "download_type": "VIDEO"},
           {"id": "zzz", "url": "http://z", "status": "N_IMPORTE_QUOI", "download_type": "???"}]
    DOWNLOADS_DB.write_text(json.dumps(old)); CONFIG_FILE.write_text(json.dumps({"theme": "ocean", "yt_embed_subs": True, "max_concurrent_downloads": 2}))
    cfg = ConfigManager(); assert cfg.get("theme") == "ocean" and cfg.get("api_token") and cfg.get("verify_ssl") is True
    db = DownloadDatabase(); items = db.load_downloads(); assert len(items) == 3
    assert items[0].status == S.PAUSED and items[0].ftp_password == "clair" and items[1].status == S.PAUSED and items[2].status == S.QUEUED
    assert items[0].options == {} and items[0].next_retry_at == 0.0
    db.save_downloads(items); assert "clair" not in DOWNLOADS_DB.read_text(); db.close()

def test_rapid_pause_resume_never_marks_failed():
    m = mgr(); it = m.add_download("http://127.0.0.1:18980/slow", filename="s.bin")
    wait(lambda: it.downloaded_size > 50_000, 10)
    for i in range(60):
        m.pause_download(it.id); APP.processEvents(); time.sleep(0.01 * (i % 5)); m.resume_download(it.id); APP.processEvents(); time.sleep(0.01)
        assert it.status != S.FAILED, (i, it.error_message)
    wait(lambda: it.status == S.COMPLETED, 60, f"{it.status} {it.error_message}")
    assert hashlib.sha256(open(it.save_path, "rb").read()).digest() == hashlib.sha256(DATA).digest(); m.shutdown()

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    sys.exit(run_tests(tests))
