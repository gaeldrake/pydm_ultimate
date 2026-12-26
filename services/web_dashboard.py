"""
PyDM Ultimate v4.2 — Tableau de bord web (FastAPI + uvicorn)

Sécurité :
  • écoute sur 127.0.0.1 par défaut (LAN seulement si activé dans les Paramètres)
  • jeton obligatoire sur toute l'API (en-tête X-PyDM-Token) + page protégée
  • contrôle du Host (anti DNS-rebinding) en mode local
  • aucune politique CORS : appels same-origin uniquement
  • rendu côté client avec échappement HTML (pas de XSS via les noms de fichiers)
"""

import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Optional

from models import DownloadStatus
from utils import is_port_available, is_valid_url

logger = logging.getLogger("PyDM_Ultimate")
_HTML = Path(__file__).with_name("dashboard.html")


class WebDashboard:
    def __init__(self, config, manager):
        self.config = config
        self.manager = manager
        self._server = None
        self._thread: Optional[threading.Thread] = None
        self.last_error = ""
        self.port = 0

    @property
    def running(self) -> bool:
        return bool(self._server and self._thread and self._thread.is_alive()
                    and getattr(self._server, "started", False))

    def url(self, with_token: bool = True) -> str:
        t = f"/?token={self.config.get('api_token')}" if with_token else "/"
        return f"http://127.0.0.1:{self.port or self.config.get('web_dashboard_port', 8080)}{t}"

    # ── Application ──────────────────────────────────────────────

    def _build_app(self):
        from fastapi import Depends, FastAPI, HTTPException, Request
        from fastapi.responses import HTMLResponse, JSONResponse

        cfg, mgr = self.config, self.manager
        lan = bool(cfg.get("web_dashboard_lan", False))
        port = self.port

        async def guard(request: Request):
            if not lan:
                host = (request.headers.get("host") or "").lower()
                if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                    raise HTTPException(403, "Hôte refusé")
            tok = request.headers.get("x-pydm-token") or request.query_params.get("token") or ""
            if not secrets.compare_digest(tok, cfg.get("api_token") or "x"):
                raise HTTPException(401, "Jeton invalide")

        app = FastAPI(title="PyDM Ultimate", docs_url=None, redoc_url=None, openapi_url=None)

        @app.middleware("http")
        async def no_store(request: Request, call_next):
            resp = await call_next(request)
            resp.headers["Cache-Control"] = "no-store"
            resp.headers["X-Content-Type-Options"] = "nosniff"
            # Le jeton peut transiter dans l'URL (contrainte de l'API) : on
            # empêche qu'il fuie via l'en-tête Referer vers un lien externe.
            resp.headers["Referrer-Policy"] = "no-referrer"
            resp.headers["X-Frame-Options"] = "DENY"
            resp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"
            return resp

        @app.get("/", response_class=HTMLResponse)
        async def index(request: Request):
            if not lan:
                host = (request.headers.get("host") or "").lower()
                if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                    raise HTTPException(403, "Hôte refusé")
            return HTMLResponse(_HTML.read_text(encoding="utf-8"))

        def row(d):
            return {
                "id": d.id, "filename": d.filename, "url": d.url,
                "status": d.status.display_name(), "status_key": d.status.name,
                "progress": round(d.progress, 1), "speed": d.speed, "eta": d.eta_seconds,
                "size": d.total_size, "downloaded": d.downloaded_size,
                "category": d.category, "platform": d.platform,
                "error": d.error_message if d.status == DownloadStatus.FAILED else "",
            }

        @app.get("/api/downloads", dependencies=[Depends(guard)])
        async def api_list():
            with mgr._lock:
                items = list(mgr.downloads)
            return {"downloads": [row(d) for d in items]}

        @app.get("/api/stats", dependencies=[Depends(guard)])
        async def api_stats():
            return mgr.get_statistics()

        @app.post("/api/downloads", dependencies=[Depends(guard)])
        async def api_add(request: Request):
            try:
                data = await request.json()
            except Exception:
                return JSONResponse({"status": "error", "msg": "JSON invalide"}, 400)
            url = str(data.get("url", "")).strip()
            if not is_valid_url(url):
                return JSONResponse({"status": "error", "msg": "URL invalide"}, 400)
            q = str(data.get("quality", "best"))
            audio = q == "audio_only"
            try:
                item, created = mgr.add_download_ex(
                    url, quality="best" if audio else q, extract_audio=audio)
            except Exception as e:
                return JSONResponse({"status": "error", "msg": str(e)}, 400)
            return {"status": "ok", "id": item.id, "duplicate": not created}

        def need(did):
            if not mgr.get_download(did):
                raise HTTPException(404, "Introuvable")

        @app.post("/api/downloads/pause-all", dependencies=[Depends(guard)])
        async def api_pause_all():
            mgr.pause_all(); return {"status": "ok"}

        @app.post("/api/downloads/resume-all", dependencies=[Depends(guard)])
        async def api_resume_all():
            mgr.resume_all(); return {"status": "ok"}

        @app.post("/api/downloads/clear-completed", dependencies=[Depends(guard)])
        async def api_clear():
            mgr.clear_completed(); return {"status": "ok"}

        @app.post("/api/downloads/{did}/pause", dependencies=[Depends(guard)])
        async def api_pause(did: str):
            need(did); mgr.pause_download(did); return {"status": "ok"}

        @app.post("/api/downloads/{did}/resume", dependencies=[Depends(guard)])
        async def api_resume(did: str):
            need(did); mgr.resume_download(did); return {"status": "ok"}

        @app.delete("/api/downloads/{did}", dependencies=[Depends(guard)])
        async def api_delete(did: str):
            need(did); mgr.remove_download(did); return {"status": "ok"}

        return app

    # ── Cycle de vie ─────────────────────────────────────────────

    def start(self) -> bool:
        if self.running:
            return True
        port = int(self.config.get("web_dashboard_port", 8080))
        lan = bool(self.config.get("web_dashboard_lan", False))
        host = "0.0.0.0" if lan else "127.0.0.1"
        self.port = port
        self.last_error = ""
        if not is_port_available(port, host):
            self.last_error = f"Port {port} déjà utilisé"
            logger.warning(f"Dashboard : {self.last_error}")
            return False
        try:
            import uvicorn
            app = self._build_app()
            cfg = uvicorn.Config(app, host=host, port=port, log_level="warning",
                                 access_log=False, lifespan="off")
            self._server = uvicorn.Server(cfg)
            self._server.install_signal_handlers = lambda: None
            self._thread = threading.Thread(target=self._server.run, daemon=True,
                                            name="WebDashboard")
            self._thread.start()
            t0 = time.time()
            while time.time() - t0 < 6 and not self._server.started and self._thread.is_alive():
                time.sleep(0.05)
            ok = bool(self._server.started)
            if not ok:
                self.last_error = "Le serveur n'a pas démarré"
            else:
                logger.info(f"Dashboard sur {host}:{port}")
            return ok
        except Exception as e:
            self.last_error = str(e)
            logger.error(f"Dashboard erreur: {e}")
            return False

    def stop(self):
        srv, th = self._server, self._thread
        if srv:
            srv.should_exit = True
        if th and th.is_alive():
            th.join(5)
        self._server = self._thread = None
