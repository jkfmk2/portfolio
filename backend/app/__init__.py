from __future__ import annotations

from flask import Flask, jsonify, request
from flask_cors import CORS
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from .cli import register_cli
from .extensions import db


def create_app(config_object: type | None = None, *, initialize: bool = False) -> Flask:
    if config_object is None:
        from .config import Config

        config_object = Config
    app = Flask(__name__)
    app.config.from_object(config_object)
    if make_url(app.config["SQLALCHEMY_DATABASE_URI"]).drivername == "sqlite+pysqlcipher":
        # SQLCipher defaults to SingletonThreadPool, which can close a connection
        # still in use by another Flask request when the thread limit is exceeded.
        options = dict(app.config.get("SQLALCHEMY_ENGINE_OPTIONS") or {})
        options["poolclass"] = NullPool
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = options
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    db.init_app(app)
    app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "[::1]"]
    allowed_origins = {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5001",
        "http://127.0.0.1:5001",
    }
    CORS(app, resources={r"/api/*": {"origins": sorted(allowed_origins)}},
         allow_headers=["Content-Type", "X-Portfolio-Request"],
         expose_headers=["Retry-After"])

    @app.before_request
    def protect_api():
        if not request.path.startswith("/api/"):
            return None
        origin = request.headers.get("Origin")
        if origin is not None and origin not in allowed_origins:
            return jsonify({"error": "forbidden_origin"}), 403
        # Browsers cannot send this header cross-origin without a successful
        # preflight. OPTIONS must remain available for trusted origins.
        if request.method != "OPTIONS" and request.headers.get("X-Portfolio-Request") != "1":
            return jsonify({"error": "missing_request_header"}), 403
        return None

    from .api import register_blueprints
    from .resource_limits import register_resource_limits

    register_resource_limits(app)
    register_blueprints(app)
    register_cli(app)

    with app.app_context():
        from .schema import initialize_database, require_current

        # Explicit opt-in is for isolated test fixtures, never ordinary startup.
        if initialize:
            initialize_database(db.engine, app.config["BASE_CURRENCY"])
        require_current(db.engine)

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok"})

    return app
