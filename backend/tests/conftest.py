import pytest
from flask.testing import FlaskClient


@pytest.fixture(autouse=True)
def api_request_header(monkeypatch):
    """Existing API tests include the required browser request header."""
    original_init = FlaskClient.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self.environ_base["HTTP_X_PORTFOLIO_REQUEST"] = "1"

    monkeypatch.setattr(FlaskClient, "__init__", init)
