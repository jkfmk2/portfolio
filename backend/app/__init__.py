from __future__ import annotations

from flask import Flask, jsonify, request
from flask_cors import CORS

from .cli import register_cli
from .config import Config
from .extensions import db


def create_app(config_object: type = Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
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
        from .models import Setting

        db.create_all()
        if db.session.get(Setting, "base_currency") is None:
            db.session.add(Setting(key="base_currency", value=app.config["BASE_CURRENCY"]))
            db.session.commit()

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok"})

    return app
