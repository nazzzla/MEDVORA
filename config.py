"""MEDVORA configuration.

Development defaults are intentionally insecure and only meant for local demos.
Production MUST provide SECRET_KEY (and a real DATABASE_URL) via environment variables.
"""
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-only-secret-change-me"
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        "sqlite:///" + os.path.join(INSTANCE_DIR, "medvora.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_DURATION = timedelta(days=7)
    REMEMBER_COOKIE_HTTPONLY = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_TIME_LIMIT = 8 * 3600
    HOSPITAL_NAME = os.environ.get("HOSPITAL_NAME", "Medvora General Hospital")
    DEMO_MODE = os.environ.get("MEDVORA_DEMO_MODE", "1") == "1"
    ENV_NAME = "development"


class DevelopmentConfig(Config):
    DEBUG = True
    ENV_NAME = "development"


class ProductionConfig(Config):
    DEBUG = False
    DEMO_MODE = os.environ.get("MEDVORA_DEMO_MODE", "0") == "1"
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    ENV_NAME = "production"

    @classmethod
    def validate(cls):
        if not os.environ.get("SECRET_KEY"):
            raise RuntimeError("SECRET_KEY environment variable is required in production")


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    DEMO_MODE = True
    ENV_NAME = "testing"


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}


class ConfigError(ValueError):
    """Raised for an unknown / invalid environment name (never fall back to development silently)."""


def resolve_config(name=None):
    """Single source of truth for environment selection (app.py, Flask CLI, seed.py, tests).

    name=None  -> FLASK_ENV from the environment; development only if FLASK_ENV is not set at all.
    A name that is not exactly one of CONFIGS (including blank, 'prod', 'staging', 'Production') -> ConfigError.
    """
    if name is None:
        name = os.environ.get("FLASK_ENV")
        if name is None:
            name = "development"
    if name not in CONFIGS:
        raise ConfigError(f"Environment '{name}' tidak dikenal. Nilai FLASK_ENV yang valid: {', '.join(CONFIGS)} "
                          f"(hapus FLASK_ENV untuk memakai development).")
    return name, CONFIGS[name]
