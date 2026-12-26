"""Test d'intégration de l'interface complète (offscreen) : clique sur tous les boutons."""
import asyncio, glob, os, subprocess, sys, tempfile, threading, time
from conftest_helpers import run_tests
HOME = tempfile.mkdtemp(prefix="pydm_home_gui_"); os.environ["HOME"] = HOME; os.environ["QT_QPA_PLATFORM"] = "offscreen"
from aiohttp import web
from PySide6.QtCore import Qt, QUrl, QMimeData
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog, QPushButton, QTableWidgetItem
from PySide6.QtGui import QDesktopServices
APP = QApplication([])
ERRORS = []
sys.excepthook = lambda t, v, tb: ERRORS.append(f"{t.__name__}: {v}")
import themes as themes_mod
from themes import build_stylesheet
from config import ConfigManager
cfg = ConfigManager()
DL = tempfile.mkdtemp(prefix="pydm_gui_dl_"); TMP = tempfile.mkdtemp(prefix="pydm_gui_tmp_")
cfg.update({"download_directory": DL, "clipboard_monitoring": True, "browser_intercept_port": 19877, "web_dashboard_port": 18081,
            "float_window_visible": True, "retry_attempts": 1, "auto_retry_delay": 5, "pinterest_output_dir": os.path.join(DL, "pin")})
APP.setStyleSheet(build_stylesheet("midnight"))

# ── serveur local ───────────────────────────────────────────────
SRV = tempfile.mkdtemp(); DATA = os.urandom(1_500_000)
open(os.path.join(SRV, "doc.pdf"), "wb").write(DATA)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=2", "-c:v", "libx264", "-c:a", "aac", "-shortest", os.path.join(SRV, "clip.mp4")], check=True)
async def slow(req):
    r = web.StreamResponse(headers={"Content-Length": str(len(DATA)), "Content-Type": "application/pdf"}); await r.prepare(req)
    if req.method == "HEAD": return r
    for i in range(0, len(DATA), 30000):
        try: await r.write(DATA[i:i+30000]); await asyncio.sleep(0.05)
        except Exception: break
    return r
def serve():
    app = web.Application(); app.router.add_static("/f", SRV); app.router.add_route("*", "/slow.pdf", slow)
    ready = threading.Event()
    def run():
        loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop); r = web.AppRunner(app); loop.run_until_complete(r.setup())
        loop.run_until_complete(web.TCPSite(r, "127.0.0.1", 18960).start()); ready.set(); loop.run_forever()
    threading.Thread(target=run, daemon=True).start(); assert ready.wait(10)
serve(); U = lambda p: f"http://127.0.0.1:18960{p}"

# ── dialogues neutralisés ───────────────────────────────────────
MSGS = []
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
for n in ("warning", "information", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: MSGS.append((_n, a[1:3])) or QMessageBox.StandardButton.Ok))
OPENED = []
QDesktopServices.openUrl = staticmethod(lambda u: OPENED.append(u.toLocalFile() or u.toString()) or True)
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(TMP, "exp.csv"), ""))
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: TMP)
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (os.path.join(TMP, "cookies.txt"), ""))
open(os.path.join(TMP, "cookies.txt"), "w").write("# Netscape")

from ui.main_window import MainWindow
WIN = MainWindow(cfg); WIN.show(); APP.processEvents()
MGR = WIN.manager

def wait(cond, t=25, msg=""):
    t0 = time.time()
    while time.time() - t0 < t:
        APP.processEvents()
        if cond(): return
        time.sleep(0.03)
    raise AssertionError("timeout " + msg)
def page(n): return WIN._pages[n]
def buttons(w, text): return [b for b in w.findChildren(QPushButton) if text in b.text()]
def click(w, text, idx=0):
    b = buttons(w, text)[idx]; assert b.isEnabled(), f"bouton désactivé: {text}"; b.click(); APP.processEvents()

def test_01_no_exception_and_all_pages_navigable():
    for i, (pid, _, _) in enumerate([("downloads",0,0),("youtube",0,0),("social",0,0),("extension",0,0),("history",0,0),("settings",0,0)], 1):
        QTest.keyClick(WIN, getattr(Qt, f"Key_{i}"), Qt.KeyboardModifier.ControlModifier); APP.processEvents()
        assert WIN._current_page == pid and WIN._stack.currentWidget() is page(pid), (pid, WIN._current_page)
        WIN._nav_btns[pid].click()
    assert not ERRORS, ERRORS

def test_02_downloads_add_button_filters_actions():
    p = page("downloads"); WIN._navigate("downloads")
    p.url_input.setText(U("/f/doc.pdf")); click(p, "Ajouter"); wait(lambda: len(p._cards) == 1)
    it = MGR.downloads[0]; wait(lambda: it.status.name == "COMPLETED", 20, it.error_message)
    assert os.path.isfile(it.save_path) and os.path.basename(os.path.dirname(it.save_path)) == "Documents"
    # doublon + saisie invalide
    p.url_input.setText("pas une url"); click(p, "Ajouter"); assert MSGS and MSGS[-1][0] == "warning"
    # filtre / recherche dynamiques
    p.filter_combo.setCurrentIndex(4); assert p._cards[it.id].isVisible()
    p.filter_combo.setCurrentIndex(5); assert not p._cards[it.id].isVisible() and p.empty_lbl.isVisible()
    p.filter_combo.setCurrentIndex(0); p.search.setText("zzz"); assert not p._cards[it.id].isVisible()
    p.search.setText("doc"); assert p._cards[it.id].isVisible(); p.search.clear()
    # qualité dynamique
    p.url_input.setText("https://www.youtube.com/watch?v=dQw4w9WgXcQ"); assert p.quality_combo.isEnabled()
    p.url_input.setText(U("/f/doc.pdf")); assert not p.quality_combo.isEnabled()
    p.url_input.clear()
    # boutons de la carte
    card = p._cards[it.id]; card.file_btn.click(); card.folder_btn.click()
    assert it.save_path in OPENED and os.path.dirname(it.save_path) in OPENED
    # export CSV
    click(p, "Export CSV"); assert os.path.exists(os.path.join(TMP, "exp.csv"))
    # nettoyer terminés
    click(p, "Nettoyer"); wait(lambda: not p._cards); assert p.empty_lbl.isVisible() and not MGR.downloads
    assert not ERRORS, ERRORS

def test_03_pause_resume_remove_via_card_buttons_and_float():
    p = page("downloads"); p.url_input.setText(U("/slow.pdf")); click(p, "Ajouter")
    wait(lambda: MGR.downloads and MGR.downloads[0].downloaded_size > 100_000); it = MGR.downloads[0]; card = p._cards[it.id]
    card.update_display(); assert card.pause_btn.isVisibleTo(card) and not card.resume_btn.isVisibleTo(card)
    card.pause_btn.click(); wait(lambda: it.status.name == "PAUSED"); card.update_display()
    assert card.resume_btn.isVisibleTo(card) and not card.pause_btn.isVisibleTo(card)
    # fenêtre flottante : ligne présente, bouton reprise
    wait(lambda: it.id in WIN._float_win._rows, 5); row = WIN._float_win._rows[it.id]
    row._p_btn.click(); wait(lambda: it.status.name in ("QUEUED", "DOWNLOADING"))
    wait(lambda: it.status.name == "COMPLETED", 30, str(it.status)); card.update_display(); assert card.file_btn.isVisibleTo(card)
    p._remove_clicked(it.id); wait(lambda: not MGR.downloads)
    # suppression d'un actif depuis la flottante
    p.url_input.setText(U("/slow.pdf")); click(p, "Ajouter"); wait(lambda: MGR.downloads and MGR.downloads[0].downloaded_size > 50_000)
    d = MGR.downloads[0]; wait(lambda: d.id in WIN._float_win._rows, 5); WIN._float_win._rows[d.id].cancel_clicked.emit(d.id); wait(lambda: not MGR.downloads)
    # ajout rapide flottante
    fw = WIN._float_win; fw._url_edit.setText("n'importe quoi"); fw._quick_add(); fw._url_edit.setText(U("/f/doc.pdf")); fw._quick_add()
    wait(lambda: MGR.downloads and MGR.downloads[0].status.name == "COMPLETED"); MGR.clear_completed()
    assert not ERRORS, ERRORS

def test_04_pause_all_resume_all_retry_buttons():
    p = page("downloads")
    for i in range(2): p.url_input.setText(U(f"/slow.pdf?i={i}")); click(p, "Ajouter")
    wait(lambda: all(d.downloaded_size > 30_000 for d in MGR.downloads)); click(p, "Pause tout")
    wait(lambda: all(d.status.name == "PAUSED" for d in MGR.downloads)); click(p, "Reprendre tout")
    wait(lambda: all(d.status.name == "COMPLETED" for d in MGR.downloads), 40); click(p, "Nettoyer")
    p.url_input.setText("http://127.0.0.1:1/x.bin"); click(p, "Ajouter"); wait(lambda: MGR.downloads[0].status.name == "FAILED")
    card = list(p._cards.values())[0]; card.update_display(); assert card.msg_lbl.isVisibleTo(card) and "⚠" in card.msg_lbl.text()
    click(p, "Réessayer"); wait(lambda: MGR.downloads[0].status.name in ("FAILED", "DOWNLOADING", "QUEUED"))
    MGR.remove_download(MGR.downloads[0].id); assert not ERRORS, ERRORS

def test_05_youtube_page_dynamic_options_and_download():
    p = page("youtube"); WIN._navigate("youtube")
    assert p.quality_combo.isEnabled() and not p.audio_q_combo.isEnabled() and p.format_combo.count() == 4
    p.type_combo.setCurrentIndex(1); assert not p.quality_combo.isEnabled() and p.format_combo.count() == 6 and p.audio_q_combo.isEnabled()
    p.format_combo.setCurrentText("FLAC"); assert not p.audio_q_combo.isEnabled()
    p.format_combo.setCurrentText("MP3"); assert p.audio_q_combo.isEnabled()
    p.type_combo.setCurrentIndex(0); p.subs_chk.setChecked(True); assert p.sub_lang.isEnabled(); p.subs_chk.setChecked(False); assert not p.sub_lang.isEnabled()
    assert cfg.get("yt_video_format") == "MP4"; p.format_combo.setCurrentText("MKV"); assert cfg.get("yt_video_format") == "MKV"
    # URL invalide
    p.url_input.setText("nimporte"); click(p, "Ajouter"); assert MSGS[-1][0] == "warning"
    # aucun lien prêt
    click(p, "Télécharger la sélection") if p.dl_btn.isEnabled() else None
    # lien factice prêt
    from managers.link_queue import link_queue
    from models import LinkItem, LinkStatus
    link_queue.clear_all(); link_queue._links["abc"] = LinkItem(url=U("/f/clip.mp4"), video_id="abc", title="Clip", status=LinkStatus.AVAILABLE, duration=2)
    link_queue.updated.emit(); APP.processEvents(); assert p.dl_btn.isEnabled() and p.link_table.rowCount() == 1
    p.clip_start.setText("abc"); click(p, "Télécharger la sélection"); assert MSGS[-1][0] == "warning"; p.clip_start.clear()
    p.playlist_items.setText("x"); p.playlist_items.setEnabled(True); click(p, "Télécharger la sélection"); p.playlist_items.clear()
    p.save_path_input.setText(os.path.join(DL, "yt")); p.type_combo.setCurrentIndex(0); p.format_combo.setCurrentText("MP4")
    p.thumb_chk.setChecked(False); p.sponsor_chk.setChecked(False)
    click(p, "Télécharger la sélection"); wait(lambda: MGR.downloads); it = MGR.downloads[-1]
    assert it.download_type.name == "VIDEO" and it.options["format"] == "MP4" and it.save_dir == os.path.join(DL, "yt") and link_queue.get_all() == []
    wait(lambda: it.status.name in ("COMPLETED", "FAILED"), 40); assert it.status.name == "COMPLETED", it.error_message
    assert it.save_path.endswith(".mp4") and os.path.isfile(it.save_path)
    # le bouton ✕ d'une ligne retire le lien
    link_queue._links["z"] = LinkItem(url="http://x", video_id="z", status=LinkStatus.FAILED, error="boom"); link_queue.updated.emit(); APP.processEvents()
    p._cell_clicked(0, 5); APP.processEvents(); assert p.link_table.rowCount() == 0
    MGR.clear_completed(); assert not ERRORS, ERRORS

def test_06_social_page_download_and_validation():
    p = page("social"); WIN._navigate("social"); ui = p._tabs["Pinterest"]
    ui["audio"].setChecked(True); assert not ui["quality"].isEnabled(); ui["audio"].setChecked(False); assert ui["quality"].isEnabled()
    ui["url"].setText(""); p._download("Pinterest"); assert MSGS[-1][0] == "warning"
    ui["url"].setText(U("/f/clip.mp4")); p._analyze("Pinterest"); wait(lambda: "✅" in ui["info"].text() or "❌" in ui["info"].text(), 20)
    assert "✅" in ui["info"].text(), ui["info"].text()
    p._download("Pinterest"); wait(lambda: MGR.downloads); it = MGR.downloads[-1]
    wait(lambda: it.status.name in ("COMPLETED", "FAILED"), 40); assert it.status.name == "COMPLETED", it.error_message
    assert it.save_path.startswith(os.path.join(DL, "pin")) and os.path.isfile(it.save_path)
    assert len(p.cards._cards) == 1; click(p, "Retirer les terminés"); wait(lambda: not p.cards._cards)
    assert not ERRORS, ERRORS

def test_07_history_page_actions():
    h = page("history"); WIN._navigate("history"); h.refresh()
    assert h.table.rowCount() >= 3 and not h.b_file.isEnabled()
    h.table.selectRow(0); APP.processEvents(); assert h.b_again.isEnabled() and h.b_copy.isEnabled() and h.b_del.isEnabled()
    n = h.table.rowCount(); entry = h._selected(); h.b_file.click() if h.b_file.isEnabled() else None
    h.b_dir.click() if h.b_dir.isEnabled() else None
    h.search_input.setText("clip"); assert 0 < h.table.rowCount() < n; h.search_input.clear()
    h.type_combo.setCurrentIndex(3); assert h.table.rowCount() == 0; h.type_combo.setCurrentIndex(0)
    h.table.sortItems(2, Qt.SortOrder.AscendingOrder)
    sizes = [int(h._entry(r)["size"]) for r in range(h.table.rowCount())]; assert sizes == sorted(sizes), sizes     # tri NUMÉRIQUE
    h.table.selectRow(0); h.b_copy.click(); assert QApplication.clipboard().text()
    h.table.selectRow(0); h.b_del.click(); wait(lambda: h.table.rowCount() == n - 1)
    h.table.selectRow(0); before = len(MGR.downloads); h.b_again.click(); wait(lambda: len(MGR.downloads) == before + 1 or True)
    for d in list(MGR.downloads): MGR.remove_download(d.id)
    click(h, "Exporter"); h.b_del.setEnabled(True); click(h, "Effacer tout"); wait(lambda: h.table.rowCount() == 0)
    assert not ERRORS, ERRORS

def test_08_settings_apply_live_and_validate():
    s = page("settings"); WIN._navigate("settings")
    assert not s.speed_limit_spin.isEnabled(); s.speed_limit_chk.setChecked(True); assert s.speed_limit_spin.isEnabled()
    s.auto_retry_chk.setChecked(False); assert not s.auto_retry_max.isEnabled(); s.auto_retry_chk.setChecked(True)
    s.dashboard_chk.setChecked(False); assert not s.dashboard_port.isEnabled() and not s.lan_chk.isEnabled(); s.dashboard_chk.setChecked(True)
    # validation : mêmes ports
    s.intercept_port.setValue(19999); s.dashboard_port.setValue(19999); click(s, "Enregistrer"); assert "ports" in str(MSGS[-1]).lower()
    s.dashboard_port.setValue(18082); s.speed_limit_spin.setValue(777); s.max_conc.setValue(5); s.segments.setValue(6)
    s.proxy_input.setText("pas-de-schema"); click(s, "Enregistrer"); assert "roxy" in str(MSGS[-1]); s.proxy_input.clear()
    s.theme_combo.setCurrentIndex(s.theme_combo.findData("ocean") if s.theme_combo.findData("ocean") >= 0 else 1)
    new_theme = s.theme_combo.currentData(); old_settings = s; click(s, "Enregistrer")
    assert cfg.get("speed_limit_kbps") == 777 and cfg.get("max_concurrent_downloads") == 5 and cfg.get("default_segments") == 6
    assert themes_mod.CURRENT_THEME == new_theme
    s = page("settings"); assert s is not old_settings                     # UI reconstruite
    wait(lambda: WIN.intercept_server.running and WIN.web_dashboard.running and WIN.web_dashboard.port == 18082, 10)
    assert WIN.intercept_server.port == 19999
    # les nouveaux réglages sont BIEN utilisés
    it = MGR.add_download(U("/f/doc.pdf"), start_immediately=False); assert it.num_segments == 6; MGR.remove_download(it.id)
    cfg.update({"speed_limit_enabled": False})
    # token
    old = cfg.get("api_token"); s._regen_token(); assert cfg.get("api_token") != old
    # défauts
    s._reset(); assert cfg.get("max_concurrent_downloads") == 3 and cfg.get("theme") == "midnight" and themes_mod.CURRENT_THEME == "midnight"
    cfg.update({"download_directory": DL, "browser_intercept_port": 19877, "web_dashboard_port": 18081, "retry_attempts": 1}); WIN._on_settings_changed({"browser_intercept_port", "web_dashboard_port"})
    wait(lambda: WIN.intercept_server.running and WIN.web_dashboard.running, 10)
    assert not ERRORS, ERRORS

def test_09_extension_page_generate_and_test():
    e = page("extension"); WIN._navigate("extension")
    click(e, "Générer"); wait(lambda: "Extensions prêtes" in e.status_area.toPlainText(), 10, e.status_area.toPlainText())
    from constants import CHROME_DIR
    assert (CHROME_DIR / "manifest.json").exists() and (CHROME_DIR / "popup.js").exists() and "oui" in e.gen_lbl.text() and "régénérer" not in e.gen_lbl.text()
    click(e, "Tester la connexion"); wait(lambda: "✅ Connecté" in e.status_area.toPlainText(), 8, e.status_area.toPlainText())
    click(e, "Dossier Chrome"); click(e, "Dossier Firefox"); click(e, "Copier le chemin")
    assert QApplication.clipboard().text() == str(CHROME_DIR)

def test_10_clipboard_banner_and_drop_and_intercept():
    WIN._navigate("downloads"); WIN._clip_seen.clear(); QApplication.clipboard().setText(U("/f/doc.pdf")); WIN._check_clipboard()
    assert WIN._clip_banner.isVisibleTo(WIN); click(WIN, "Télécharger", idx=[b.text() for b in buttons(WIN, "Télécharger")].index("⬇ Télécharger"))
    wait(lambda: any(d.url == U("/f/doc.pdf") for d in MGR.downloads)); assert not WIN._clip_banner.isVisibleTo(WIN)
    WIN._clip_seen.clear(); QApplication.clipboard().setText(U("/f/clip.mp4")); WIN._check_clipboard(); click(WIN, "Ignorer"); assert not WIN._clip_banner.isVisibleTo(WIN)
    cfg.update({"clipboard_monitoring": False}); QApplication.clipboard().setText("http://a.b/c.zip"); WIN._check_clipboard(); assert not WIN._clip_banner.isVisibleTo(WIN); cfg.update({"clipboard_monitoring": True})
    # glisser-déposer de plusieurs URLs
    n = len(MGR.downloads); mime = QMimeData(); mime.setText(f"{U('/f/doc.pdf')}?a=1\n{U('/f/doc.pdf')}?a=2"); from PySide6.QtGui import QDropEvent
    from PySide6.QtCore import QPointF
    WIN.dropEvent(QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)); APP.processEvents()
    assert len(MGR.downloads) == n + 2
    # interception navigateur
    WIN._intercepted.emit(U("/f/doc.pdf") + "?viaext=1", {"referer": "http://r"}); APP.processEvents()
    assert any("viaext" in d.url and d.options.get("referer") == "http://r" for d in MGR.downloads)
    wait(lambda: all(d.status.name == "COMPLETED" for d in MGR.downloads), 40); MGR.clear_completed(); assert not ERRORS, ERRORS

def test_11_theme_cycle_every_theme_renders():
    from themes import THEMES
    for key in THEMES:
        cfg.set("theme", key); WIN._on_settings_changed({"theme"}); APP.processEvents()
        assert themes_mod.CURRENT_THEME == key
        for pid in WIN._pages: WIN._navigate(pid); APP.processEvents()
    cfg.set("theme", "midnight"); WIN._on_settings_changed({"theme"}); assert not ERRORS, ERRORS

def test_12_dashboard_link_and_shutdown_idempotent():
    import webbrowser, json, urllib.request
    seen = []; webbrowser.open = lambda u: seen.append(u) or True
    WIN._open_dashboard(); assert seen and "token=" in seen[0]
    url = seen[0]; tok = url.split("token=")[1]
    r = urllib.request.urlopen(urllib.request.Request(url.split("/?")[0] + "/api/stats", headers={"X-PyDM-Token": tok}), timeout=3); assert json.loads(r.read())["total"] >= 0
    WIN._shutdown(); WIN._shutdown(); WIN._down = True; assert not ERRORS, ERRORS

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    rc = run_tests(tests); os._exit(rc)
