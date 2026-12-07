"""Aplicación Flask: ensamblado, cabeceras de seguridad y servicio del frontend."""
import sys
from pathlib import Path

# Permite ejecutar tanto `python backend/app.py` como `python -m backend.app`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "backend"

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from .config import Config
from .database import close_db, init_db
from .routes import admin as admin_routes
from .routes import participants as participant_routes
from .utils import ApiError

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


def create_app(overrides: dict | None = None) -> Flask:
    config = Config()
    app = Flask(__name__, static_folder=None)
    app.config.from_object(config)
    if overrides:
        app.config.update(overrides)

    init_db(app.config["DATABASE"])
    app.teardown_appcontext(close_db)
    app.register_blueprint(admin_routes.bp)
    app.register_blueprint(participant_routes.bp)

    frontend = app.config["FRONTEND_DIR"]

    # ------------------------------------------------ protección entre orígenes
    @app.before_request
    def same_origin_only():
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.path.startswith("/api/"):
            origin = request.headers.get("Origin")
            if origin and origin.split("://", 1)[-1] != request.host:
                raise ApiError(403, "Origen no permitido.")

    # --------------------------------------------------------- cabeceras
    @app.after_request
    def security_headers(resp):
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        else:
            resp.headers.setdefault("Cache-Control", "no-cache")
        return resp

    # ------------------------------------------------------------ errores
    @app.errorhandler(ApiError)
    def handle_api_error(exc: ApiError):
        body = {"error": exc.message}
        body.update(exc.extra)
        resp = jsonify(body)
        resp.status_code = exc.status
        if exc.status == 429 and "retry_after" in exc.extra:
            resp.headers["Retry-After"] = str(exc.extra["retry_after"])
        return resp

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        if request.path.startswith("/api/"):
            messages = {404: "Recurso no encontrado.", 405: "Método no permitido.", 413: "La solicitud es demasiado grande."}
            return jsonify({"error": messages.get(exc.code, exc.description)}), exc.code
        if exc.code == 404:
            return send_from_directory(frontend, "404.html"), 404
        return exc

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        app.logger.exception("Error no controlado")
        if request.path.startswith("/api/"):
            return jsonify({"error": "Ocurrió un error interno. Inténtalo de nuevo."}), 500
        return "Error interno", 500

    # ------------------------------------------------------------ frontend
    @app.get("/")
    def index():
        return send_from_directory(frontend, "index.html")

    @app.get("/admin")
    def admin_page():
        return send_from_directory(frontend, "admin.html")

    @app.get("/e/<token>")
    def participant_page(token):
        return send_from_directory(frontend, "participante.html")

    @app.get("/<path:filename>")
    def static_files(filename):
        return send_from_directory(frontend, filename)

    return app


if __name__ == "__main__":
    app = create_app()
    cfg = app.config
    print(f"\n  Angelito en http://{cfg['HOST']}:{cfg['PORT']}\n")
    app.run(host=cfg["HOST"], port=cfg["PORT"], debug=cfg["DEBUG"])
