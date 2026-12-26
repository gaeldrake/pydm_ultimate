import asyncio, os, subprocess, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_links_"); os.environ["HOME"] = HOME; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from aiohttp import web
from PySide6.QtWidgets import QApplication, QWidget
APP = QApplication([])
from managers.link_queue import LinkQueue, link_key
from models import LinkStatus

SRV = tempfile.mkdtemp()
for i in (1, 2): subprocess.run(["ffmpeg","-y","-loglevel","error","-f","lavfi","-i","testsrc=duration=1:size=64x64:rate=5","-c:v","libx264",os.path.join(SRV,f"v{i}.mp4")],check=True)
PAGE = "<html><head><title>Liste</title></head><body>" + "".join(f'<video src="/f/v{i}.mp4"></video>' for i in (1, 2)) + "</body></html>"
async def page(req): return web.Response(text=PAGE, content_type="text/html")
app = web.Application(); app.router.add_static("/f", SRV); app.router.add_get("/pl", page)
ready = threading.Event()
def run():
    loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop); r = web.AppRunner(app); loop.run_until_complete(r.setup())
    loop.run_until_complete(web.TCPSite(r, "127.0.0.1", 18990).start()); ready.set(); loop.run_forever()
threading.Thread(target=run, daemon=True).start(); assert ready.wait(10)
B = "http://127.0.0.1:18990"
KEEP = []   # évite la destruction (GC) de QObjects pendant que des threads d'analyse tournent
def wait(c, t=30):
    t0 = time.time()
    while time.time() - t0 < t:
        APP.processEvents()
        if c(): return
        time.sleep(0.03)
    raise AssertionError("timeout")

def test_keys_distinguish_video_playlist_and_other():
    a = link_key("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijk"); b = link_key("https://www.youtube.com/playlist?list=PLabcdefghijk")
    assert a == "dQw4w9WgXcQ" and b == "pl_PLabcdefghijk" and link_key("http://x/a") != link_key("http://x/b") and link_key("https://youtu.be/dQw4w9WgXcQ") == a

def test_real_fetch_ok_fail_playlist_and_dedup():
    lq = LinkQueue(); KEEP.append(lq); lq.start_watchdog(); ups = []; lq.updated.connect(lambda: ups.append(1))
    k1, c1 = lq.add_ex(f"{B}/f/v1.mp4"); k2, c2 = lq.add_ex(f"{B}/pl"); k3, c3 = lq.add_ex(f"{B}/f/absent.mp4"); k1b, c1b = lq.add_ex(f"{B}/f/v1.mp4")
    assert c1 and c2 and c3 and not c1b and k1 == k1b and lq.add(f"{B}/f/v1.mp4") is None
    wait(lambda: all(l.status in (LinkStatus.AVAILABLE, LinkStatus.FAILED) for l in lq.get_all()))
    assert lq.get(k1).status == LinkStatus.AVAILABLE and lq.get(k1).title
    assert lq.get(k3).status == LinkStatus.FAILED and lq.get(k3).error
    c = lq.counts(); assert c["available"] >= 1 and c["failed"] == 1 and ups
    lq.retry(k3); assert lq.get(k3).status in (LinkStatus.PENDING, LinkStatus.PROCESSING)
    wait(lambda: lq.get(k3).status == LinkStatus.FAILED); lq.retry_all_failed(); wait(lambda: lq.get(k3).status == LinkStatus.FAILED)
    lq.remove(k3); assert lq.get(k3) is None; lq.clear_all(); assert lq.get_all() == []

def test_no_deadlock_when_slot_reads_queue_during_readd():
    lq = LinkQueue(); KEEP.append(lq)
    class P(QWidget):
        def refresh(self): lq.get_all(); lq.counts()
    p = P(); KEEP.append(p); lq.updated.connect(p.refresh)
    k, _ = lq.add_ex(f"{B}/f/absent.mp4"); lq.start_watchdog(); wait(lambda: lq.get(k).status == LinkStatus.FAILED)
    done = threading.Event()
    def go(): lq.add_ex(f"{B}/f/absent.mp4"); done.set()
    # depuis le thread UI (comme dans l'application) : doit rendre la main
    lq.add_ex(f"{B}/f/absent.mp4"); lq.retry(k); wait(lambda: lq.get(k).status == LinkStatus.FAILED)

def test_stalled_link_is_failed_by_watchdog():
    lq = LinkQueue(); KEEP.append(lq); lq.start_watchdog()
    k, _ = lq.add_ex("http://10.255.255.1/video.mp4")        # IP non routable → l'analyse reste bloquée
    from datetime import datetime, timedelta
    wait(lambda: lq.get(k).status == LinkStatus.PROCESSING, 5)
    lq.get(k).started_at = datetime.now() - timedelta(seconds=120); lq._check_stalled()
    assert lq.get(k).status == LinkStatus.FAILED and "Délai" in lq.get(k).error

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    rc = run_tests(tests)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
