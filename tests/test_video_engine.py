import asyncio, glob, hashlib, os, subprocess, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_vid_"); os.environ["HOME"] = HOME
from aiohttp import web
from config import ConfigManager
from engines import video_engine as ve
from engines.video_engine import VideoEngine, quality_height
from models import DownloadItem, DownloadStatus, DownloadType

SRV = tempfile.mkdtemp(prefix="pydm_vsrv_"); OUT = tempfile.mkdtemp(prefix="pydm_vout_")
PORT = 18900
# vraie vidéo (3 s, avec son) + gros faux mp4 pour les tests de pause/annulation
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=15",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-c:a", "aac", "-shortest",
                os.path.join(SRV, "real.mp4")], check=True)
BIG = os.urandom(6_000_000); open(os.path.join(SRV, "big.mp4"), "wb").write(BIG)
BIG_SHA = hashlib.sha256(BIG).hexdigest()

async def slow(req):
    rng = req.headers.get("Range"); start = 0; status = 200
    h = {"Content-Type": "video/mp4", "Accept-Ranges": "bytes"}
    if rng:
        start = int(rng.split("=")[1].split("-")[0]); status = 206
        h["Content-Range"] = f"bytes {start}-{len(BIG)-1}/{len(BIG)}"
    h["Content-Length"] = str(len(BIG) - start)
    r = web.StreamResponse(status=status, headers=h); await r.prepare(req)
    if req.method == "HEAD": return r
    pos = start
    try:
        while pos < len(BIG):
            await r.write(BIG[pos:pos+65536]); pos += 65536; await asyncio.sleep(0.05)
    except Exception: pass
    return r

def serve():
    app = web.Application()
    app.router.add_static("/files", SRV)
    app.router.add_route("*", "/slow.mp4", slow)
    ready = threading.Event()
    def run():
        loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
        r = web.AppRunner(app); loop.run_until_complete(r.setup())
        loop.run_until_complete(web.TCPSite(r, "127.0.0.1", PORT).start()); ready.set(); loop.run_forever()
    threading.Thread(target=run, daemon=True).start(); assert ready.wait(10)
serve()

def eng(**c):
    cfg = ConfigManager(); cfg.update({"yt_embed_thumbnail": False, "yt_sponsorblock": False, **c}); return VideoEngine(cfg), cfg
def mk(path, **kw):
    d = tempfile.mkdtemp(dir=OUT)
    it = DownloadItem(url=f"http://127.0.0.1:{PORT}{path}", download_type=DownloadType.VIDEO, save_dir=d, **kw)
    return it

def test_quality_mapping():
    for q in ("best", "Best Available", "Meilleure qualité", "", None): assert quality_height(q) is None, q
    assert quality_height("1080p (Full HD)") == 1080 and quality_height("2160p (4K)") == 2160 and quality_height("480p") == 480

def test_opts_best_has_no_height_cap():
    e, _ = eng(); it = mk("/x", video_quality="best"); o = e._build_opts(it)
    assert "height<=" not in o["format"], o["format"]
    it2 = mk("/x", video_quality="720p (HD)"); assert "height<=720" in e._build_opts(it2)["format"]

def test_opts_playlist_and_notes_not_clip():
    e, _ = eng(); it = mk("/x", is_playlist=True, playlist_items="1-3,5", notes="ma note perso")
    o = e._build_opts(it)
    assert o["noplaylist"] is False and o["playlist_items"] == "1-3,5"
    assert "download_ranges" not in o and "%(playlist_title)" in o["outtmpl"]
    it2 = mk("/x"); assert e._build_opts(it2)["noplaylist"] is True

def test_opts_clip_and_options_override():
    e, _ = eng(); it = mk("/x"); it.options = {"clip_start": "0:10", "clip_end": "0:20", "format": "WEBM",
                                               "subs": True, "sub_lang": "fr"}
    o = e._build_opts(it)
    assert "download_ranges" in o and o["merge_output_format"] == "webm" and o["format_sort"][1] == "vcodec:vp9"
    assert o["writesubtitles"] and o["subtitleslangs"] == ["fr"]
    it2 = mk("/x", video_extract_audio=True); it2.options = {"subs": True, "audio_format": "FLAC", "audio_quality": "128 kbps"}
    o2 = e._build_opts(it2); assert "writesubtitles" not in o2
    ex = [p for p in o2["postprocessors"] if p["key"] == "FFmpegExtractAudio"][0]
    assert ex["preferredcodec"] == "flac" and ex["preferredquality"] == "128"

def test_opts_without_ffmpeg(monkeypatch=None):
    orig = ve.has_ffmpeg; ve.has_ffmpeg = lambda: False
    try:
        e, _ = eng(yt_embed_thumbnail=True, yt_sponsorblock=True); o = e._build_opts(mk("/x", video_quality="720p"))
        assert o["postprocessors"] == [] and "+" not in o["format"], o["format"]
    finally: ve.has_ffmpeg = orig

def test_real_video_download():
    e, _ = eng(); it = mk("/files/real.mp4", video_quality="best"); ev = []
    e.set_callback("status_change", lambda d, s: ev.append(s.name))
    e.download(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert os.path.isfile(it.save_path) and it.filename.endswith(".mp4") and it.total_size == os.path.getsize(it.save_path) > 1000
    assert ev[0] == "EXTRACTING" and "DOWNLOADING" in ev and ev[-1] == "COMPLETED", ev

def test_audio_extraction_mp3():
    e, _ = eng(); it = mk("/files/real.mp4", video_extract_audio=True); it.options = {"audio_format": "MP3", "audio_quality": "128 kbps"}
    ev = []; e.set_callback("status_change", lambda d, s: ev.append(s.name)); e.download(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert it.save_path.endswith(".mp3") and os.path.getsize(it.save_path) > 1000 and "MERGING" in ev, (it.save_path, ev)

def test_http_404_failed_friendly():
    e, _ = eng(); it = mk("/files/nope.mp4"); e.download(it)
    assert it.status == DownloadStatus.FAILED and it.error_message, it.error_message

def test_stop_before_start_is_honoured():
    e, _ = eng(); it = mk("/slow.mp4"); e.pause(it.id); e.download(it)
    assert it.status == DownloadStatus.PAUSED and not os.listdir(it.save_dir)

def test_pause_keeps_part_and_resume_completes():
    e, _ = eng(); it = mk("/slow.mp4")
    th = threading.Thread(target=e.download, args=(it,)); th.start(); time.sleep(1.5)
    e.pause(it.id); th.join(10)
    assert it.status == DownloadStatus.PAUSED, (it.status, it.error_message)
    assert glob.glob(os.path.join(it.save_dir, "*.part")), os.listdir(it.save_dir)
    e.reset(it.id); e.download(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert hashlib.sha256(open(it.save_path, "rb").read()).hexdigest() == BIG_SHA

def test_cancel_removes_only_own_files():
    e, _ = eng(); it = mk("/slow.mp4")
    foreign = os.path.join(it.save_dir, "autre_telechargement.mkv.part"); open(foreign, "wb").write(b"x" * 100)
    th = threading.Thread(target=e.download, args=(it,)); th.start(); time.sleep(1.2)
    e.cancel(it.id); th.join(10)
    assert it.status == DownloadStatus.CANCELLED, (it.status, it.error_message)
    left = os.listdir(it.save_dir)
    assert left == ["autre_telechargement.mkv.part"], left

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    sys.exit(run_tests(tests))
