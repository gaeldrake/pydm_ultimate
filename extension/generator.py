"""
PyDM Ultimate v4.2 — Browser Extension Generator (Chrome MV3 + Firefox MV2)
"""

import json
import logging
from pathlib import Path

from constants import APP_VERSION, CHROME_DIR, FIREFOX_DIR

logger = logging.getLogger("PyDM_Ultimate")


def _pil():
    """Import PARESSEUX de Pillow : l'application démarre sans lui (extension
    générée sans icônes), et le coût d'import n'est payé qu'à la génération."""
    try:
        from PIL import Image, ImageDraw
        return Image, ImageDraw
    except ImportError:
        return None, None


def icons_available() -> bool:
    return _pil()[0] is not None


def generate_extension_icons(output_dir: Path) -> bool:
    """Écrit icon16/48/128.png. Retourne False si Pillow est absent."""
    Image, ImageDraw = _pil()
    if Image is None or ImageDraw is None:
        logger.warning("Pillow absent : icônes d'extension non générées")
        return False
    for size in [16, 48, 128]:
        img    = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw   = ImageDraw.Draw(img)
        padding = max(1, size // 10)
        draw.rounded_rectangle(
            [padding, padding, size - padding - 1, size - padding - 1],
            radius=size // 4,
            fill="#00b4d8",
        )
        cx, cy = size // 2, size // 2
        aw = max(2, size // 8)
        sh = max(3, size // 4)
        hw = max(4, size // 3)
        hh = max(3, size // 5)
        bw = max(4, size // 3)
        draw.rectangle([cx - aw, cy - sh, cx + aw, cy + 1], fill="white")
        draw.polygon([(cx - hw, cy), (cx + hw, cy), (cx, cy + hh + 2)], fill="white")
        base_y = cy + hh + max(2, size // 10)
        draw.rectangle([cx - bw, base_y, cx + bw, base_y + max(1, size // 12)], fill="white")
        img.save(output_dir / f"icon{size}.png")
    return True


def generate_browser_extension(port: int = 9876, token: str = "", dashboard_port: int = 8080) -> dict:
    """Génère les extensions Chrome (MV3) et Firefox (MV2).

    Le jeton est intégré aux fichiers : ils authentifient l'extension auprès de
    PyDM. Aucun JavaScript inline (interdit par la CSP des extensions)."""
    cfg = json.dumps({"port": port, "token": token, "dashboard": dashboard_port, "version": APP_VERSION})

    POPUP_HTML = f'''<!DOCTYPE html>
<html><head><meta charset="UTF-8"><link rel="stylesheet" href="popup.css"></head>
<body>
<div class="header"><div><div class="title">⬇ PyDM Ultimate</div><div class="sub">DOWNLOAD MANAGER v{APP_VERSION}</div></div></div>
<div class="status"><div class="dot wait" id="dot"></div><span id="status-text">Connexion…</span></div>
<div class="stats">
<div class="stat"><div class="sv" id="st-active">0</div><div class="sl">Actifs</div></div>
<div class="stat"><div class="sv" id="st-speed">0 B/s</div><div class="sl">Vitesse</div></div>
</div>
<div class="url-area">
<input type="url" id="url-input" class="url-input" placeholder="https://…">
<button class="btn" id="dl-btn">➕ Télécharger</button>
<button class="btn btn-sec" id="dash-btn">🌐 Tableau de bord</button>
<label class="chk"><input type="checkbox" id="intercept"> Intercepter les téléchargements du navigateur</label>
</div>
<div class="info" id="info">Port {port}</div>
<script src="config.js"></script><script src="popup.js"></script>
</body></html>'''

    POPUP_CSS = '''body{width:320px;min-height:200px;background:#0d1117;color:#c9d1d9;font-family:'Segoe UI',system-ui,sans-serif;font-size:13px;margin:0}
.header{background:#161b22;padding:14px 16px;border-bottom:1px solid #30363d}
.title{font-size:15px;font-weight:800;color:#f0f6fc}.sub{font-size:10px;color:#00b4d8;letter-spacing:1px}
.status{display:flex;align-items:center;gap:8px;padding:10px 16px;font-size:12px}
.dot{width:8px;height:8px;border-radius:50%}.dot.ok{background:#3fb950}.dot.err{background:#f85149}.dot.wait{background:#d29922}
.url-area{padding:12px 16px}
.url-input{width:100%;padding:8px 12px;background:#21262d;border:1.5px solid #30363d;color:#c9d1d9;border-radius:7px;font-size:12px;box-sizing:border-box}
.url-input:focus{outline:none;border-color:#ff4757}
.btn{display:block;width:100%;padding:10px;background:#ff4757;color:#fff;border:none;border-radius:7px;font-weight:700;font-size:13px;cursor:pointer;margin-top:8px}
.btn:hover{background:#ff6b81}.btn:disabled{background:#30363d;color:#6c6c88;cursor:default}
.btn-sec{background:#21262d;color:#c9d1d9;border:1px solid #30363d;margin-top:6px}.btn-sec:hover{border-color:#ff4757}
.chk{display:flex;gap:6px;align-items:center;margin-top:10px;font-size:11px;color:#8b949e}
.info{padding:8px 16px;font-size:11px;color:#8b949e;text-align:center;border-top:1px solid #21262d}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:0 16px}
.stat{background:#21262d;border:1px solid #30363d;border-radius:7px;padding:8px;text-align:center}
.sv{font-size:16px;font-weight:700;color:#ff4757}.sl{font-size:10px;color:#8b949e;margin-top:2px}'''

    CONFIG_JS = f"self.PYDM = {cfg};\n"

    COMMON_JS = '''const BASE = 'http://127.0.0.1:' + PYDM.port;
async function pydm(path, body) {
  const o = {headers: {'X-PyDM-Token': PYDM.token}, signal: AbortSignal.timeout(4000)};
  if (body) { o.method = 'POST'; o.headers['Content-Type'] = 'application/json'; o.body = JSON.stringify(body); }
  const r = await fetch(BASE + path, o);
  return r.json().then(j => ({ok: r.ok, status: r.status, data: j}));
}'''

    POPUP_JS = COMMON_JS + '''
const $ = id => document.getElementById(id);
const fs = b => { if (!b || b < 1) return '0 B'; const u = ['B','KB','MB','GB']; let i = 0, s = b; while (s >= 1024 && i < 3) { s /= 1024; i++; } return (i ? s.toFixed(1) : Math.round(s)) + ' ' + u[i]; };
async function refresh() {
  try {
    const r = await pydm('/stats');
    if (r.status === 401) { $('dot').className = 'dot err'; $('status-text').textContent = 'Jeton invalide — régénérez l\\'extension'; return; }
    $('dot').className = 'dot ok'; $('status-text').textContent = 'Connecté à PyDM';
    $('st-active').textContent = r.data.active || 0; $('st-speed').textContent = fs(r.data.total_speed) + '/s';
  } catch (e) { $('dot').className = 'dot err'; $('status-text').textContent = 'PyDM injoignable (application fermée ?)'; }
}
async function add() {
  const url = $('url-input').value.trim(); if (!url) return;
  const b = $('dl-btn'); b.disabled = true; b.textContent = '…';
  try {
    const r = await pydm('/download', {url});
    b.textContent = r.ok ? '✓ Ajouté' : '✗ ' + (r.data.msg || 'Erreur'); if (r.ok) $('url-input').value = '';
  } catch (e) { b.textContent = '✗ PyDM injoignable'; }
  setTimeout(() => { b.disabled = false; b.textContent = '➕ Télécharger'; }, 1500);
}
$('dl-btn').addEventListener('click', add);
$('url-input').addEventListener('keydown', e => { if (e.key === 'Enter') add(); });
$('dash-btn').addEventListener('click', () => chrome.tabs.create({url: 'http://127.0.0.1:' + PYDM.dashboard + '/?token=' + encodeURIComponent(PYDM.token)}));
chrome.storage.local.get({intercept: false}, v => { $('intercept').checked = !!v.intercept; });
$('intercept').addEventListener('change', e => chrome.storage.local.set({intercept: e.target.checked}));
chrome.tabs.query({active: true, currentWindow: true}, tabs => { const u = tabs && tabs[0] && tabs[0].url; if (u && /^https?:/.test(u)) $('url-input').value = u; });
refresh(); setInterval(refresh, 2000);
'''

    BACKGROUND_JS = ('''if (typeof importScripts === 'function') { importScripts('config.js'); }
''' + COMMON_JS + '''
function send(url, extra) {
  return pydm('/download', Object.assign({url}, extra || {})).catch(() => null);
}
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({id: 'pydm-download', title: '⬇ Télécharger avec PyDM Ultimate',
                              contexts: ['link', 'video', 'audio', 'image', 'page']});
});
chrome.contextMenus.onClicked.addListener(info => {
  const url = info.linkUrl || info.srcUrl || info.pageUrl;
  if (url) send(url, {referer: info.pageUrl});
});
chrome.downloads.onCreated.addListener(item => {
  chrome.storage.local.get({intercept: false}, async v => {
    if (!v.intercept) return;
    const url = item.finalUrl || item.url;
    if (!/^https?:/.test(url || '')) return;
    const r = await send(url, {referer: item.referrer || ''});
    if (r && r.ok) { chrome.downloads.cancel(item.id, () => chrome.downloads.erase({id: item.id})); }
  });
});
''')

    CHROME_MANIFEST = {
        "manifest_version": 3, "name": "PyDM Ultimate Downloader", "version": APP_VERSION,
        "description": "Envoie vos téléchargements vers PyDM Ultimate",
        "permissions": ["contextMenus", "activeTab", "downloads", "storage"],
        "host_permissions": [f"http://127.0.0.1:{port}/*"],
        "action": {"default_popup": "popup.html"},
        "background": {"service_worker": "background.js"},
    }
    FIREFOX_MANIFEST = {
        "manifest_version": 2, "name": "PyDM Ultimate Downloader", "version": APP_VERSION,
        "description": "Envoie vos téléchargements vers PyDM Ultimate",
        "permissions": ["contextMenus", "activeTab", "downloads", "storage", f"http://127.0.0.1:{port}/*"],
        "browser_action": {"default_popup": "popup.html"},
        "background": {"scripts": ["config.js", "background.js"], "persistent": False},
        "browser_specific_settings": {"gecko": {"id": "pydm-ultimate@extension"}},
    }

    had_icons = True
    for ext_dir, manifest in [(CHROME_DIR, CHROME_MANIFEST), (FIREFOX_DIR, FIREFOX_MANIFEST)]:
        ext_dir.mkdir(parents=True, exist_ok=True)
        icons_ok = generate_extension_icons(ext_dir)
        had_icons = had_icons and icons_ok
        if icons_ok:
            if "icons" not in manifest:
                manifest["icons"] = ({"16": "icon16.png", "48": "icon48.png",
                                      "128": "icon128.png"} if manifest is CHROME_MANIFEST
                                     else {"48": "icon48.png", "128": "icon128.png"})
            target = manifest["action"] if "action" in manifest else manifest["browser_action"]
            target.setdefault("default_icon", {"16": "icon16.png", "48": "icon48.png",
                                               "128": "icon128.png"} if "action" in manifest
                              else {"48": "icon48.png"})
        for old in ("content.js",):
            try:
                (ext_dir / old).unlink()
            except OSError:
                pass
        (ext_dir / "popup.html").write_text(POPUP_HTML, encoding="utf-8")
        (ext_dir / "popup.css").write_text(POPUP_CSS, encoding="utf-8")
        (ext_dir / "popup.js").write_text(POPUP_JS, encoding="utf-8")
        (ext_dir / "config.js").write_text(CONFIG_JS, encoding="utf-8")
        (ext_dir / "background.js").write_text(BACKGROUND_JS, encoding="utf-8")
        (ext_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    logger.info("Extension générée: Chrome → %s, Firefox → %s%s", CHROME_DIR, FIREFOX_DIR,
                "" if had_icons else " (sans icônes : Pillow absent)")
    return {"chrome": str(CHROME_DIR), "firefox": str(FIREFOX_DIR), "icons": had_icons}
