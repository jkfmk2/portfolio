import pytest

from app import create_app
from tests.config import TestConfigBase


@pytest.fixture
def client(tmp_path):
    class TestConfig(TestConfigBase):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'security.db').as_posix()}"

    return create_app(TestConfig, initialize=True).test_client()


def test_missing_header_is_rejected(client):
    client.environ_base.pop("HTTP_X_PORTFOLIO_REQUEST")
    assert client.get("/api/accounts").status_code == 403
    assert client.post("/api/market/update").status_code == 403


def test_untrusted_origin_cannot_read_or_write(client):
    headers = {"Origin": "https://evil.example"}
    for method in (client.get, client.post, client.options):
        response = method("/api/accounts", headers=headers)
        assert response.status_code == 403
        assert "Access-Control-Allow-Origin" not in response.headers


def test_trusted_origin_preflight_and_request(client):
    origin = "http://localhost:5173"
    response = client.options("/api/accounts", headers={
        "Origin": origin,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-Portfolio-Request",
    })
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == origin
    assert "x-portfolio-request" in response.headers["Access-Control-Allow-Headers"].lower()
    response = client.get("/api/accounts", headers={"Origin": origin})
    assert response.status_code == 200


def test_untrusted_host_is_rejected(client):
    assert client.get("/api/accounts", headers={"Host": "evil.example:5001"}).status_code == 400


@pytest.mark.parametrize("path", [
    "/api/reports/income?from=0002-01-01&to=2026-01-01",
    "/api/reports/irr?from=0001-01-01&to=0001-01-02",
    "/api/portfolio/history?from=2000-01-01&to=9999-12-31",
    "/api/portfolio/history?from=2000-01-01&to=2026-01-01&interval=day",
])
def test_expensive_ranges_are_rejected(client, path):
    response = client.get(path)
    assert response.status_code == 400
    assert response.get_json()["error"] == "date_range_too_large"


def test_oversized_json_is_rejected(client):
    response = client.post("/api/accounts", data=b'{"name":"' + b"a" * (1024 * 1024) + b'"}',
                           content_type="application/json")
    assert response.status_code == 413


def test_market_updates_do_not_overlap(client, monkeypatch):
    from app.api import market

    def update():
        assert client.post("/api/market/update").status_code == 429
        return {"ok": True}

    monkeypatch.setattr(market, "update_market_data", update)
    assert client.post("/api/market/update").status_code == 200


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_values_rejected(client, value):
    response = client.post("/api/fx-rates", json={
        "base_currency": "USD", "quote_currency": "TWD",
        "date": "2026-01-01", "rate": value,
    })
    assert response.status_code == 400


def test_negative_price_rejected(client):
    assert client.post("/api/prices", json={
        "instrument_id": 1, "date": "2026-01-01", "close": -1,
    }).status_code == 400


def test_negative_limit_cannot_return_all_rows(client):
    account = client.post("/api/accounts", json={"name": "test"}).get_json()
    for _ in range(3):
        assert client.post("/api/transactions", json={
            "account_id": account["id"], "type": "deposit",
            "trade_date": "2026-01-01", "gross_amount": 1,
        }).status_code == 201
    result = client.get("/api/transactions?limit=-1").get_json()
    assert result["total"] == 3
    assert len(result["items"]) == 1


def test_market_update_cooldown(client, monkeypatch):
    from app.api import market
    monkeypatch.setattr(market, "update_market_data", lambda: {"ok": True})
    assert client.post("/api/market/update").status_code == 200
    response = client.post("/api/market/update")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_report_slots_are_bounded_and_released(client, monkeypatch):
    from app.api import reports
    depth = 0

    def build(*args):
        nonlocal depth
        depth += 1
        try:
            nested = client.application.test_client().get("/api/reports/income")
            assert nested.status_code == (429 if depth == 2 else 200)
            return {}
        finally:
            depth -= 1

    monkeypatch.setattr(reports, "build_income_report", build)
    assert client.get("/api/reports/income").status_code == 200
    assert client.get("/api/reports/income").status_code == 200
