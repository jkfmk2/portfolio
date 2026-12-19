class TestConfigBase:
    """Deterministic defaults for tests, independent of the user's configuration."""

    TESTING = True
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 1024 * 1024
    BASE_CURRENCY = "TWD"
