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
