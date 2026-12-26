import asyncio, hashlib, os, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_ftp_"); os.environ["HOME"] = HOME
from config import ConfigManager
from engines.ftp_engine import FTPEngine, part_path
from models import DownloadItem, DownloadStatus, DownloadType
from constants import KNOWN_HOSTS

SRV = tempfile.mkdtemp(prefix="pydm_ftpsrv_"); OUT = tempfile.mkdtemp(prefix="pydm_ftpout_")
DATA = os.urandom(3_000_000); SHA = hashlib.sha256(DATA).hexdigest()
open(os.path.join(SRV, "big.bin"), "wb").write(DATA)
open(os.path.join(SRV, "with space.bin"), "wb").write(DATA[:100000])
FTP_PORT, SFTP_PORT = 12121, 12222

def start_ftp():
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import FTPServer
    a = DummyAuthorizer(); a.add_user("bob", "pw", SRV, perm="elr"); a.add_anonymous(SRV, perm="elr")
    h = FTPHandler; h.authorizer = a
    srv = FTPServer(("127.0.0.1", FTP_PORT), h)
    threading.Thread(target=srv.serve_forever, kwargs={"handle_exit": False}, daemon=True).start()
    return srv

def start_sftp(keyfile=None):
    import asyncssh
    ready = threading.Event(); box = {}
    class S(asyncssh.SSHServer):
        def password_auth_supported(self): return True
        def validate_password(self, u, p): return u == "bob" and p == "pw"
    async def main(port):
        key = asyncssh.generate_private_key("ssh-rsa")
        box["srv"] = await asyncssh.listen("127.0.0.1", port, server_factory=S, server_host_keys=[key],
            sftp_factory=lambda chan: asyncssh.SFTPServer(chan, chroot=SRV.encode()))
        ready.set(); await box["srv"].wait_closed()
    loop = asyncio.new_event_loop(); box["loop"] = loop
    def run(): asyncio.set_event_loop(loop); loop.run_until_complete(main(box["port"]))
    return box, ready, run

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
def mk(url, name="o.bin", dtype=DownloadType.FTP, **kw):
    d = tempfile.mkdtemp(dir=OUT)
    return DownloadItem(url=url, filename=name, save_path=os.path.join(d, name), download_type=dtype, **kw)

_ftp = {}
def ensure_ftp():
    if "s" not in _ftp: _ftp["s"] = start_ftp(); time.sleep(0.3)
def eng(**cfg):
    c = ConfigManager(); c.update({"retry_attempts": 2, "speed_limit_enabled": False, **cfg}); return FTPEngine(c)

async def test_ftp_download_ok():
    ensure_ftp(); e = eng()
    it = mk(f"ftp://bob:pw@127.0.0.1:{FTP_PORT}/big.bin"); await e.download_ftp(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert sha(it.save_path) == SHA and it.total_size == len(DATA)

async def test_ftp_anonymous_and_encoded_path():
    ensure_ftp(); e = eng()
    it = mk(f"ftp://127.0.0.1:{FTP_PORT}/with%20space.bin"); await e.download_ftp(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert os.path.getsize(it.save_path) == 100000

async def test_ftp_resume_from_partial():
    ensure_ftp(); e = eng()
    it = mk(f"ftp://bob:pw@127.0.0.1:{FTP_PORT}/big.bin")
    os.makedirs(os.path.dirname(it.save_path), exist_ok=True)
    open(part_path(it), "wb").write(DATA[:1_234_567])
    await e.download_ftp(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert sha(it.save_path) == SHA

async def test_ftp_bad_password_not_retryable():
    ensure_ftp(); e = eng()
    it = mk(f"ftp://bob:nope@127.0.0.1:{FTP_PORT}/big.bin"); await e.download_ftp(it)
    assert it.status == DownloadStatus.FAILED and "dentifiants" in it.error_message and not it.error_retryable, it.error_message

async def test_ftp_missing_file():
    ensure_ftp(); e = eng()
    it = mk(f"ftp://bob:pw@127.0.0.1:{FTP_PORT}/absent.bin"); await e.download_ftp(it)
    assert it.status == DownloadStatus.FAILED and "introuvable" in it.error_message, it.error_message

async def test_ftp_pause_resume_cancel():
    ensure_ftp(); e = eng(speed_limit_enabled=True, speed_limit_kbps=1500)
    it = mk(f"ftp://bob:pw@127.0.0.1:{FTP_PORT}/big.bin")
    t = asyncio.create_task(e.download_ftp(it)); await asyncio.sleep(0.8)
    e.pause(it.id); await asyncio.wait_for(t, 5)
    assert it.status == DownloadStatus.PAUSED and os.path.exists(part_path(it))
    e.config.update({"speed_limit_enabled": False})
    await e.download_ftp(it)
    assert it.status == DownloadStatus.COMPLETED and sha(it.save_path) == SHA
    it2 = mk(f"ftp://bob:pw@127.0.0.1:{FTP_PORT}/big.bin"); e.config.update({"speed_limit_enabled": True, "speed_limit_kbps": 800})
    t = asyncio.create_task(e.download_ftp(it2)); await asyncio.sleep(0.6)
    e.cancel(it2.id); await asyncio.wait_for(t, 5)
    assert it2.status == DownloadStatus.CANCELLED and not os.path.exists(part_path(it2))

async def test_ftp_connection_refused_retryable():
    e = eng(); it = mk("ftp://127.0.0.1:1/x.bin"); await e.download_ftp(it)
    assert it.status == DownloadStatus.FAILED and it.error_retryable, it.error_message

def sftp_session(port=SFTP_PORT):
    box, ready, run = start_sftp(); box["port"] = port
    th = threading.Thread(target=run, daemon=True); th.start(); assert ready.wait(10)
    return box
def sftp_stop(box):
    box["loop"].call_soon_threadsafe(box["srv"].close); time.sleep(0.3)

def test_sftp_ok_resume_and_tofu():
    if KNOWN_HOSTS.exists(): KNOWN_HOSTS.unlink()
    box = sftp_session(); e = eng()
    it = mk(f"sftp://bob:pw@127.0.0.1:{SFTP_PORT}/big.bin", dtype=DownloadType.SFTP)
    e.download_sftp(it)
    assert it.status == DownloadStatus.COMPLETED, it.error_message
    assert sha(it.save_path) == SHA and KNOWN_HOSTS.exists()       # clé mémorisée (TOFU)
    it2 = mk(f"sftp://bob:pw@127.0.0.1:{SFTP_PORT}/big.bin", dtype=DownloadType.SFTP)
    os.makedirs(os.path.dirname(it2.save_path), exist_ok=True)
    open(part_path(it2), "wb").write(DATA[:999_999])
    e.download_sftp(it2)
    assert it2.status == DownloadStatus.COMPLETED and sha(it2.save_path) == SHA, it2.error_message
    it3 = mk(f"sftp://bob:bad@127.0.0.1:{SFTP_PORT}/big.bin", dtype=DownloadType.SFTP)
    e.download_sftp(it3)
    assert it3.status == DownloadStatus.FAILED and not it3.error_retryable, it3.error_message
    sftp_stop(box)
    # Nouveau serveur = nouvelle clé d'hôte → doit être REFUSÉ
    box2 = sftp_session()
    it4 = mk(f"sftp://bob:pw@127.0.0.1:{SFTP_PORT}/big.bin", dtype=DownloadType.SFTP)
    e.download_sftp(it4)
    assert it4.status == DownloadStatus.FAILED and "hôte" in it4.error_message, it4.error_message
    sftp_stop(box2)

def test_sftp_pause_cancel():
    box = sftp_session(); e = eng(speed_limit_enabled=True, speed_limit_kbps=700)
    if KNOWN_HOSTS.exists(): KNOWN_HOSTS.unlink()
    it = mk(f"sftp://bob:pw@127.0.0.1:{SFTP_PORT}/big.bin", dtype=DownloadType.SFTP)
    th = threading.Thread(target=e.download_sftp, args=(it,)); th.start(); time.sleep(1.5)
    e.pause(it.id); th.join(8)
    assert it.status == DownloadStatus.PAUSED, (it.status, it.error_message)
    th = threading.Thread(target=e.download_sftp, args=(it,)); th.start(); time.sleep(1.0)
    e.cancel(it.id); th.join(8)
    assert it.status == DownloadStatus.CANCELLED and not os.path.exists(part_path(it))
    sftp_stop(box)

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    sys.exit(run_tests(tests))
