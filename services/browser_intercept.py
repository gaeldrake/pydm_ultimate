"""
PyDM Ultimate v4.2 — Serveur d'interception navigateur (Flask + werkzeug)

Sécurité :
  • 127.0.0.1 uniquement
  • jeton (X-PyDM-Token) obligatoire sur /download et /stats
  • toute requête portant un en-tête Origin qui n'est pas celui d'une extension
    (chrome-extension:// / moz-extension://) est refusée : un site web ne peut
    donc plus déclencher de téléchargements
"""

import logging
import secrets
import threading
from typing import Callable, Optional

from flask import Flask, jsonify, request

from constants import APP_NAME, APP_VERSION
from utils import is_port_available, is_valid_url

logger = logging.getLogger("PyDM_Ultimate")
_EXT_ORIGINS = ("chrome-extension://", "moz-extension://")


class BrowserInterceptServer:
    def __init__(self, config, on_url_received: Callable, stats_provider: Callable = None):
        """on_url_received(url: str, extra: dict) ; stats_provider() -> dict."""
        self.config = config
        self.on_url_received = on_url_received
        self.stats_provider = stats_provider
        self._app = Flask("PyDM_Intercept")
        self._app.logger.setLevel(logging.WARNING)
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        self._server = None
        self._thread: Optional[threading.Thread] = None
        self.last_error = ""
        self.port = 0
        self._setup_routes()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # ── Routes ───────────────────────────────────────────────────

    def _origin_ok(self) -> bool:
        origin = request.headers.get("Origin")
        return origin is None or origin.startswith(_EXT_ORIGINS)

    def _token_ok(self) -> bool:
        tok = request.headers.get("X-PyDM-Token", "")
        return secrets.compare_digest(tok, self.config.get("api_token") or "x")

    def _setup_routes(self):
        app = self._app

        @app.before_request
        def guard():
            if not self._origin_ok():
                return jsonify({"status": "error", "msg": "Origine refusée"}), 403
            if request.method == "OPTIONS":
                return None                               # préflight de l'extension

        @app.after_request
        def cors(resp):
            origin = request.headers.get("Origin")
            if origin and origin.startswith(_EXT_ORIGINS):
                resp.headers["Access-Control-Allow-Origin"] = origin
                resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-PyDM-Token"
                resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
                resp.headers["Vary"] = "Origin"
            resp.headers["Cache-Control"] = "no-store"
            return resp

        @app.route("/ping", methods=["GET", "OPTIONS"])
        def ping():
            return jsonify({"status": "ok", "app": APP_NAME, "version": APP_VERSION,
                            "auth": self._token_ok()})

        @app.route("/stats", methods=["GET", "OPTIONS"])
        def stats():
            if request.method == "OPTIONS":
                return ("", 204)
            if not self._token_ok():
                return jsonify({"status": "error", "msg": "Jeton invalide"}), 401
            return jsonify(self.stats_provider() if self.stats_provider else {})

        @app.route("/download", methods=["POST", "OPTIONS"])
        def download():
            if request.method == "OPTIONS":
                return ("", 204)
            if not self._token_ok():
                return jsonify({"status": "error", "msg": "Jeton invalide"}), 401
            data = request.get_json(silent=True) or {}
            urls = data.get("urls") or [data.get("url", "")]
            extra = {k: data[k] for k in ("referer", "filename", "quality", "audio") if k in data}
            added = 0
            for u in urls:
                u = str(u or "").strip()
                if is_valid_url(u):
                    try:
                        self.on_url_received(u, dict(extra))
                        added += 1
                    except Exception as e:
                        logger.error(f"Interception: {e}")
            if not added:
                return jsonify({"status": "error", "msg": "URL invalide"}), 400
            return jsonify({"status": "ok", "added": added})

    # ── Cycle de vie ─────────────────────────────────────────────

    def start(self) -> bool:
        if self.running:
            return True
        from werkzeug.serving import make_server
        port = int(self.config.get("browser_intercept_port", 9876))
        self.port, self.last_error = port, ""
        if not is_port_available(port):
            self.last_error = f"Port {port} déjà utilisé"
            logger.warning(f"Interception : {self.last_error}")
            return False
        try:
            self._server = make_server("127.0.0.1", port, self._app, threaded=True)
        except Exception as e:
            self.last_error = str(e)
            logger.error(f"Interception erreur: {e}")
            return False
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True,
                                        name="BrowserIntercept")
        self._thread.start()
        logger.info(f"Interception navigateur sur 127.0.0.1:{port}")
        return True

    def stop(self):
        srv, th = self._server, self._thread
        if srv:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        if th and th.is_alive():
            th.join(3)
        self._server = self._thread = None
