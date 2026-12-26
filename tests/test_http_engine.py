import asyncio, hashlib, os, shutil, sys, tempfile, time
from conftest_helpers import run_tests, ROOT
from aiohttp import web

HOME = tempfile.mkdtemp(prefix="pydm_home_")
os.environ["HOME"] = HOME
from config import ConfigManager
from engines.http_engine import HTTPDownloadEngine
from models import DownloadItem, DownloadStatus
from constants import TEMP_DIR

DATA = os.urandom(3_000_000)
SHA = hashlib.sha256(DATA).hexdigest()
OUT = tempfile.mkdtemp(prefix="pydm_out_")
PORT = 18765
flaky = {"n": 0}
drops = {"n": 0}

async def ok(req):            return web.FileResponse(_file())
def _file():
    p = os.path.join(OUT, "_src.bin")
    if not os.path.exists(p): open(p, "wb").write(DATA)
    return p
async def nohead(req):       return web.FileResponse(_file())
async def chunked(req):
    r = web.StreamResponse(); await r.prepare(req)
    for i in range(0, len(DATA), 65536): await r.write(DATA[i:i+65536])
    return r
async def lying(req):         return web.Response(body=DATA, headers={"Accept-Ranges": "bytes"})
async def notfound(req):      return web.Response(status=404)
async def flapping(req):
    if req.method == "GET" and "Range" in req.headers and flaky["n"] < 2:
        flaky["n"] += 1; return web.Response(status=503)
    return web.FileResponse(_file())
async def dropper(req):
    """Coupe la connexion après 1 Mo, une seule fois par segment."""
    rng = req.headers.get("Range")
    if req.method == "GET" and rng and drops["n"] < 2:
        start = int(rng.split("=")[1].split("-")[0])
        if start < 1_000_000 or True:
            drops["n"] += 1
            resp = web.StreamResponse(status=206, headers={
                "Content-Length": str(len(DATA) - start),
                "Content-Range": f"bytes {start}-{len(DATA)-1}/{len(DATA)}",
                "Accept-Ranges": "bytes"})
            await resp.prepare(req)
            await resp.write(DATA[start:start+300_000])
            req.transport.close()
            return resp
    return web.FileResponse(_file())
async def slow(req):
    rng = req.headers.get("Range")
    start, end = 0, len(DATA) - 1
    status = 200
    h = {"Accept-Ranges": "bytes"}
    if rng:
        a, b = rng.split("=")[1].split("-")
        start = int(a); end = int(b) if b else end
        status = 206; h["Content-Range"] = f"bytes {start}-{end}/{len(DATA)}"
    h["Content-Length"] = str(end - start + 1)
    resp = web.StreamResponse(status=status, headers=h)
    await resp.prepare(req)
    if req.method == "HEAD": return resp
    pos = start
    while pos <= end:
        n = min(32768, end - pos + 1)
        await resp.write(DATA[pos:pos+n]); pos += n
        await asyncio.sleep(0.08)
    return resp
async def disp(req):
    return web.FileResponse(_file(), headers={"Content-Disposition": 'attachment; filename="../../evil name.bin"'})
async def redirect(req):      raise web.HTTPFound("/ok")
async def auth(req):
    import base64
    h = req.headers.get("Authorization", "")
    if h != "Basic " + base64.b64encode(b"bob:pw").decode(): return web.Response(status=401)
    return web.FileResponse(_file())

def make_app():
    app = web.Application()
    app.router.add_route("*", "/ok", ok)
    app.router.add_get("/nohead", nohead, allow_head=False)
    app.router.add_get("/chunked", chunked, allow_head=False)
    app.router.add_get("/lying", lying)
    app.router.add_get("/404", notfound)
    app.router.add_route("*", "/flap", flapping)
    app.router.add_route("*", "/drop", dropper)
    app.router.add_route("*", "/slow", slow)
    app.router.add_route("*", "/disp", disp)
    app.router.add_get("/redir", redirect)
    app.router.add_route("*", "/auth", auth)
    return app

class Env:
    async def __aenter__(self):
        flaky["n"] = 0; drops["n"] = 0
        self.runner = web.AppRunner(make_app()); await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", PORT).start()
        self.cfg = ConfigManager(); self.cfg.update({"retry_attempts": 4, "speed_limit_enabled": False})
        self.eng = HTTPDownloadEngine(self.cfg)
        self.events = []
        self.eng.set_callback("status_change", lambda d, s: self.events.append(s.name))
        return self
    async def __aexit__(self, *a): await self.runner.cleanup()
    def item(self, path, name="f.bin", **kw):
        d = tempfile.mkdtemp(dir=OUT)
        it = DownloadItem(url=f"http://127.0.0.1:{PORT}{path}", filename=name,
                          save_path=os.path.join(d, name), num_segments=4, **kw)
        return it

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

async def test_multisegment_ok():
    async with Env() as e:
        it = e.item("/ok"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert sha(it.save_path) == SHA and it.total_size == len(DATA)
        assert "MERGING" in e.events and it.resumable

async def test_head_refused_gets_full_file():
    async with Env() as e:
        it = e.item("/nohead"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert sha(it.save_path) == SHA, os.path.getsize(it.save_path)

async def test_chunked_unknown_size():
    async with Env() as e:
        it = e.item("/chunked"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert sha(it.save_path) == SHA and it.total_size == len(DATA) and not it.resumable

async def test_range_ignored_falls_back():
    async with Env() as e:
        it = e.item("/lying"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert os.path.getsize(it.save_path) == len(DATA) and sha(it.save_path) == SHA

async def test_404_fails_not_retryable():
    async with Env() as e:
        it = e.item("/404"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.FAILED
        assert "404" in it.error_message and it.error_retryable is False

async def test_503_retried_then_ok():
    async with Env() as e:
        it = e.item("/flap"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert sha(it.save_path) == SHA and flaky["n"] == 2

async def test_connection_drop_resumes_segment():
    async with Env() as e:
        it = e.item("/drop"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert sha(it.save_path) == SHA and drops["n"] >= 1

async def test_pause_then_resume_identical():
    async with Env() as e:
        it = e.item("/slow")
        t1 = asyncio.create_task(e.eng.execute_download(it))
        await asyncio.sleep(0.8)
        e.eng.pause(it.id); await asyncio.wait_for(t1, 5)
        assert it.status == DownloadStatus.PAUSED and not e.eng.is_running(it.id)
        part = it.downloaded_size; assert 0 < part < len(DATA)
        assert os.path.isdir(os.path.join(str(TEMP_DIR), it.id))     # temp conservé
        await e.eng.execute_download(it)                              # reprise
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert sha(it.save_path) == SHA
        assert not os.path.exists(os.path.join(str(TEMP_DIR), it.id))

async def test_cancel_cleans_temp():
    async with Env() as e:
        it = e.item("/slow")
        t1 = asyncio.create_task(e.eng.execute_download(it))
        await asyncio.sleep(0.5); e.eng.cancel(it.id); await asyncio.wait_for(t1, 5)
        assert it.status == DownloadStatus.CANCELLED
        assert not os.path.exists(os.path.join(str(TEMP_DIR), it.id))
        assert not os.path.exists(it.save_path)

async def test_content_disposition_sanitized():
    async with Env() as e:
        it = e.item("/disp", name="disp"); it.filename_auto = True
        await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        assert it.filename == "evil name.bin" and os.path.dirname(it.save_path).startswith(OUT)
        assert os.path.exists(it.save_path)

async def test_never_overwrites_existing():
    async with Env() as e:
        it = e.item("/ok"); os.makedirs(os.path.dirname(it.save_path), exist_ok=True)
        open(it.save_path, "wb").write(b"precieux")
        await e.eng.execute_download(it)
        assert open(os.path.join(os.path.dirname(it.save_path), "f.bin"), "rb").read() == b"precieux"
        assert it.filename == "f (1).bin" and sha(it.save_path) == SHA

async def test_redirect_followed():
    async with Env() as e:
        it = e.item("/redir"); await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED and sha(it.save_path) == SHA

async def test_basic_auth_in_url():
    async with Env() as e:
        it = e.item("/auth"); it.url = f"http://bob:pw@127.0.0.1:{PORT}/auth"
        await e.eng.execute_download(it)
        assert it.status == DownloadStatus.COMPLETED, it.error_message
        it2 = e.item("/auth"); await e.eng.execute_download(it2)
        assert it2.status == DownloadStatus.FAILED and "uthentification" in it2.error_message

async def test_global_speed_limit():
    async with Env() as e:
        e.cfg.update({"speed_limit_enabled": True, "speed_limit_kbps": 1000})
        it = e.item("/ok"); t0 = time.time(); await e.eng.execute_download(it)
        dt = time.time() - t0
        assert it.status == DownloadStatus.COMPLETED and sha(it.save_path) == SHA
        # 3 Mo à ~1 Mo/s ≈ 3 s (avec 4 segments : limite GLOBALE, pas par segment)
        assert 2.0 < dt < 6.0, dt

async def test_connection_refused_is_failed_retryable():
    async with Env() as e:
        it = e.item("/ok"); it.url = "http://127.0.0.1:1/x"
        await e.eng.execute_download(it)
        assert it.status == DownloadStatus.FAILED and it.error_retryable is True, it.error_message

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    sys.exit(run_tests(tests))
