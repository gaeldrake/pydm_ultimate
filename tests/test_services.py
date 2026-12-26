import json, os, sys, tempfile, time, threading, urllib.request, urllib.error
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_svc_"); os.environ["HOME"] = HOME; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QCoreApplication
APP = QCoreApplication.instance() or QCoreApplication([])
from config import ConfigManager
from managers.download_manager import DownloadManager
from services.browser_intercept import BrowserInterceptServer
from services.web_dashboard import WebDashboard

cfg = ConfigManager(); cfg.update({"browser_intercept_port": 19876, "web_dashboard_port": 18080,
                                    "download_directory": tempfile.mkdtemp(), "api_token": "T0K"})
got = []
def req(url, method="GET", data=None, headers=None):
    h = dict(headers or {}); body = None
    if data is not None: body = json.dumps(data).encode(); h.setdefault("Content-Type", "application/json")
    r = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp: return resp.status, resp.read().decode(), {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e: return e.code, e.read().decode(), {k.lower(): v for k, v in e.headers.items()}

I = "http://127.0.0.1:19876"; D = "http://127.0.0.1:18080"
srv = BrowserInterceptServer(cfg, lambda u, e: got.append((u, e)), lambda: {"active": 2, "total_speed": 1234})
mgr = DownloadManager(cfg); dash = WebDashboard(cfg, mgr)

def test_intercept_start_and_ping():
    assert srv.start() and srv.running
    s, b, _ = req(I + "/ping"); assert s == 200 and json.loads(b)["status"] == "ok"

def test_intercept_requires_token():
    s, b, _ = req(I + "/download", "POST", {"url": "http://x.com/a.zip"}); assert s == 401 and not got
    s, b, _ = req(I + "/stats"); assert s == 401

def test_intercept_accepts_valid_with_token_and_extension_origin():
    h = {"X-PyDM-Token": "T0K", "Origin": "chrome-extension://abcdef"}
    s, b, hd = req(I + "/download", "POST", {"url": "http://x.com/a.zip", "referer": "http://r"}, h)
    assert s == 200 and got and got[-1][0] == "http://x.com/a.zip" and got[-1][1]["referer"] == "http://r"
    assert hd.get("access-control-allow-origin") == "chrome-extension://abcdef"
    s, b, _ = req(I + "/stats", headers=h); assert s == 200 and json.loads(b)["active"] == 2
    s, b, hd = req(I + "/download", "OPTIONS", headers={"Origin": "moz-extension://zz", "Access-Control-Request-Method": "POST"})
    assert s in (200, 204)

def test_intercept_blocks_web_page_origin_even_with_token():
    n = len(got)
    s, b, _ = req(I + "/download", "POST", {"url": "http://evil.com/x.exe"}, {"X-PyDM-Token": "T0K", "Origin": "https://evil.example"})
    assert s == 403 and len(got) == n

def test_intercept_rejects_invalid_url_and_multi():
    h = {"X-PyDM-Token": "T0K"}
    assert req(I + "/download", "POST", {"url": "javascript:alert(1)"}, h)[0] == 400
    s, b, _ = req(I + "/download", "POST", {"urls": ["http://a.com/1.zip", "bad", "ftp://b.com/2.zip"]}, h)
    assert s == 200 and json.loads(b)["added"] == 2

def test_intercept_stop_releases_port():
    srv.stop(); assert not srv.running
    try: req(I + "/ping"); raise AssertionError("encore joignable")
    except (urllib.error.URLError, ConnectionError): pass
    assert srv.start(); srv.stop()

def test_dashboard_start_binds_loopback_and_needs_token():
    assert dash.start() and dash.running
    s, b, _ = req(D + "/api/downloads"); assert s == 401
    s, b, _ = req(D + "/api/downloads", headers={"X-PyDM-Token": "bad"}); assert s == 401
    s, b, hd = req(D + "/api/downloads", headers={"X-PyDM-Token": "T0K"}); assert s == 200 and "downloads" in json.loads(b)
    assert hd.get("cache-control") == "no-store"

def test_dashboard_page_and_xss_safe_page_script():
    s, b, hd = req(D + "/"); assert s == 200 and "PyDM Ultimate" in b
    assert "const esc" in b and "innerHTML" in b and "${esc(d.filename)}" in b and "${d.filename}" not in b
    assert "default-src 'self'" in hd.get("content-security-policy", "")

def test_dashboard_rejects_foreign_host_header():
    s, _, _ = req(D + "/api/stats", headers={"X-PyDM-Token": "T0K", "Host": "evil.com"}); assert s == 403

def test_dashboard_add_pause_resume_remove_flow():
    h = {"X-PyDM-Token": "T0K"}
    s, b, _ = req(D + "/api/downloads", "POST", {"url": "http://127.0.0.1:1/x.bin", "quality": "best"}, h); assert s == 200
    did = json.loads(b)["id"]
    s, b, _ = req(D + "/api/downloads", "POST", {"url": "http://127.0.0.1:1/x.bin"}, h); assert json.loads(b)["duplicate"] is True
    assert req(D + "/api/downloads", "POST", {"url": "nope"}, h)[0] == 400
    assert req(D + f"/api/downloads/{did}/pause", "POST", headers=h)[0] == 200
    assert req(D + f"/api/downloads/{did}/resume", "POST", headers=h)[0] == 200
    assert req(D + "/api/downloads/zzzz/pause", "POST", headers=h)[0] == 404
    assert req(D + "/api/downloads/pause-all", "POST", headers=h)[0] == 200
    assert req(D + "/api/downloads/resume-all", "POST", headers=h)[0] == 200
    assert req(D + f"/api/downloads/{did}", "DELETE", headers=h)[0] == 200
    assert req(D + "/api/downloads/clear-completed", "POST", headers=h)[0] == 200
    assert json.loads(req(D + "/api/downloads", headers=h)[1])["downloads"] == []

def test_dashboard_audio_option_and_stop():
    h = {"X-PyDM-Token": "T0K"}
    s, b, _ = req(D + "/api/downloads", "POST", {"url": "http://127.0.0.1:1/y.mp3", "quality": "audio_only"}, h)
    it = mgr.get_download(json.loads(b)["id"]); assert it.video_extract_audio is True
    mgr.remove_download(it.id); dash.stop(); assert not dash.running
    try: req(D + "/", headers=h); raise AssertionError("encore joignable")
    except (urllib.error.URLError, ConnectionError): pass

def test_dashboard_port_busy_reports_error():
    import socket
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 18080)); s.listen(1)
    try:
        d2 = WebDashboard(cfg, mgr); assert d2.start() is False and "18080" in d2.last_error
    finally: s.close()

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items(), key=lambda kv: kv[1].__code__.co_firstlineno if hasattr(kv[1], "__code__") else 0) if k.startswith("test_")]
    rc = run_tests(tests); mgr.shutdown(); sys.exit(rc)
