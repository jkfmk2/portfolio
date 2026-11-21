from __future__ import annotations

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Account


@pytest.fixture()
def app(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
        BASE_CURRENCY = "TWD"

    application = create_app(TestConfig)
    with application.app_context():
        db.drop_all()
        db.create_all()
        yield application


def _account(name="玉山證券", **kwargs):
    defaults = dict(name=name, broker="玉山", account_type="broker", currency="TWD")
    defaults.update(kwargs)
    return Account(**defaults)


def test_update_account_fields(app):
    client = app.test_client()
    with app.app_context():
        db.session.add(_account())
        db.session.commit()

    response = client.patch(
        "/api/accounts/1",
        json={
            "name": "Firstrade",
            "broker": "Firstrade",
            "account_type": "bank",
            "currency": "usd",
            "note": "海外交割戶",
            "is_active": False,
        },
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["name"] == "Firstrade"
    assert body["broker"] == "Firstrade"
    assert body["account_type"] == "bank"
    assert body["currency"] == "USD"
    assert body["note"] == "海外交割戶"
    assert body["is_active"] is False

    with app.app_context():
        stored = db.session.get(Account, 1)
        assert stored.currency == "USD"
        assert stored.is_active is False


def test_partial_update_keeps_other_fields(app):
    client = app.test_client()
    with app.app_context():
        db.session.add(_account(note="原備註"))
        db.session.commit()

    response = client.patch("/api/accounts/1", json={"name": "新名稱"})

    assert response.status_code == 200
    body = response.get_json()
    assert body["name"] == "新名稱"
    assert body["broker"] == "玉山"
    assert body["currency"] == "TWD"
    assert body["note"] == "原備註"
    assert body["is_active"] is True


def test_update_account_rejects_invalid_type(app):
    client = app.test_client()
    with app.app_context():
        db.session.add(_account())
        db.session.commit()

    response = client.patch("/api/accounts/1", json={"account_type": "crypto"})

    assert response.status_code == 400
    assert response.get_json()["error"] == "validation_error"


def test_update_missing_account_returns_404(app):
    client = app.test_client()
    response = client.patch("/api/accounts/999", json={"name": "X"})

    assert response.status_code == 404
    assert response.get_json()["error"] == "account_not_found"
