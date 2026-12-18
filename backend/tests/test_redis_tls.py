import pytest
from unittest.mock import patch

from app.core.config import Settings
from app.services.queue.redis import get_redis_settings
from app.services.security.login_rate_limiter import get_redis_client


@pytest.mark.parametrize("enabled", [True, False])
def test_queue_redis_tls(enabled):
    settings = Settings(
        _env_file=None,
        environment="development",
        redis_ssl=enabled,
    )

    with patch(
        "app.services.queue.redis.get_settings",
        return_value=settings,
    ):
        result = get_redis_settings()

    assert result.ssl is enabled
    assert result.ssl_cert_reqs == "required"
    assert result.ssl_check_hostname is enabled


@pytest.mark.parametrize("enabled", [True, False])
def test_login_redis_tls(enabled):
    settings = Settings(
        _env_file=None,
        environment="development",
        redis_ssl=enabled,
    )

    with patch(
        "app.services.security.login_rate_limiter.get_settings",
        return_value=settings,
    ), patch(
        "app.services.security.login_rate_limiter.Redis"
    ) as redis_class:
        get_redis_client()

    kwargs = redis_class.call_args.kwargs

    assert kwargs["ssl"] is enabled
    assert kwargs["ssl_cert_reqs"] == "required"
    assert kwargs["ssl_check_hostname"] is enabled


def test_redis_tls_environment_variable(monkeypatch):
    monkeypatch.setenv("REDIS_SSL", "true")

    settings = Settings(
        _env_file=None,
        environment="development",
    )

    assert settings.redis_ssl is True
