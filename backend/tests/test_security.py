import pytest

from app import create_app
from app.config import Config


@pytest.fixture
def client(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'security.db').as_posix()}"

    return create_app(TestConfig).test_client()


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
