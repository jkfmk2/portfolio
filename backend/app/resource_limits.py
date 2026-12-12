from threading import BoundedSemaphore, Lock
from time import monotonic

from flask import jsonify, request


def register_resource_limits(app):
    reports = BoundedSemaphore(2)
    market_lock = Lock()
    next_update = 0.0

    @app.before_request
    def limit_work():
        nonlocal next_update
        if request.method == "GET" and request.path in {
            "/api/portfolio/history", "/api/reports/income", "/api/reports/irr",
        }:
            if not reports.acquire(blocking=False):
                return jsonify(error="reports_busy"), 429, {"Retry-After": "1"}
            request.environ["portfolio.report_slot"] = True
        if request.method == "POST" and request.path == "/api/market/update":
            with market_lock:
                now = monotonic()
                if now < next_update:
                    return jsonify(error="market_update_cooldown"), 429, {
                        "Retry-After": str(max(1, int(next_update - now) + 1))
                    }
                next_update = now + 60

    @app.teardown_request
    def release_work(_error):
        if request.environ.pop("portfolio.report_slot", False):
            reports.release()
