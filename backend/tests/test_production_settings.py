from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.db.session import build_database_url

def production_settings(**overrides):
    values = {
        "environment": "production",
        "debug": False,
        "database_url": (
            "postgresql://engineos_user@example/database"
        ),
        "postgres_password": "test-db-password",
        "redis_password": "test-redis-password",
        "jwt_secret_key": (
            "Abc123!Def456@Ghi789#Jkl012$Mno345"
            "Pqr678%Stu901"
        ),
        "gemini_api_key": "test-key-not-real",
        "cors_origins": "https://engineos.example.com",
    }

    values.update(overrides)

    return Settings(
        _env_file=None,
        **values,
    )

def test_valid_production_configuration():
    settings = production_settings()

    assert settings.debug is False
    assert settings.allowed_cors_origins == [
        "https://engineos.example.com"
    ]

@pytest.mark.parametrize(
    "overrides",
    [
        {"debug": True},
        {"database_url": ""},
        {"jwt_secret_key": "short"},
        {"gemini_api_key": ""},
        {"cors_origins": "*"},
        {"cors_origins": "http://localhost:3000"},
        {"cors_origins": ""},
        {"environment": "prodution"},
        {"database_url": "sqlite:///local.db"},
        {"database_url": "invalid-url"},
        {"database_url": "postgresql://example/database"},
        {"postgres_password": ""},
        {"redis_password": ""},
        {"redis_host": ""},
        {"redis_port": 0},
        {"redis_port": 65536},
        {"redis_database": -1},
        {"jwt_secret_key": "x" * 64},
        {"jwt_secret_key": "changeme" * 8},
        {"cors_origins": "https://"},
        {"cors_origins": "https://example.com/path"},
        {"cors_origins": "https://example.com?q=1"},
        {"cors_origins": "https://example.com#fragment"},
        {"cors_origins": "https://user@example.com"},
        {"cors_origins": "https://example.com:99999"},
        {"cors_origins": "https://*.example.com"},
        {"cors_origins": "https://example.com/"},
    ],
)
def test_invalid_production_configuration(overrides):
    with pytest.raises(ValidationError):
        production_settings(**overrides)

def test_development_cors_configuration():
    settings = Settings(
        _env_file=None,
        environment="development",
        cors_origins=(
            "http://localhost:3000, "
            "http://127.0.0.1:3000"
        ),
    )

    assert settings.allowed_cors_origins == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

def test_environment_normalization():
    settings = production_settings(
        environment=" PRODUCTION "
    )

    assert settings.environment == "production"

def test_staging_requires_secure_configuration():
    with pytest.raises(ValidationError):
        production_settings(
            environment="staging",
            debug=True,
        )

def test_duplicate_cors_origins_removed():
    settings = production_settings(
        cors_origins=(
            "https://example.com,"
            "https://example.com"
        )
    )

    assert settings.allowed_cors_origins == [
        "https://example.com"
    ]

def test_database_url_preserves_connection_options():
    settings = SimpleNamespace(
        database_url=(
            "postgresql://custom_user@db.example.com:5544/"
            "custom_database?sslmode=verify-full"
            "&connect_timeout=10"
        ),
        postgres_password="test-password",
    )

    url = build_database_url(settings)

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "custom_user"
    assert url.host == "db.example.com"
    assert url.port == 5544
    assert url.database == "custom_database"
    assert url.password == "test-password"
    assert url.query["sslmode"] == "verify-full"
    assert url.query["connect_timeout"] == "10"

def test_database_url_password_fallback():
    settings = SimpleNamespace(
        database_url=(
            "postgresql://user:test-password@localhost/db"
        ),
        postgres_password="",
    )

    url = build_database_url(settings)

    assert url.password == "test-password"

def test_database_url_rejects_non_postgresql():
    settings = SimpleNamespace(
        database_url="sqlite:///local.db",
        postgres_password="",
    )

    with pytest.raises(ValueError):
        build_database_url(settings)

def test_validation_error_hides_sensitive_inputs():
    secret = "private-test-password-12345"

    with pytest.raises(ValidationError) as exc:
        production_settings(
            debug=True,
            postgres_password=secret,
        )

    assert secret not in str(exc.value)