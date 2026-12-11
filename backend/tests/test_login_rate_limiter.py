
from unittest.mock import MagicMock, Mock, patch

import pytest

from fastapi import HTTPException
from redis.exceptions import ConnectionError

from app.services.security.login_rate_limiter import (
    enforce_login_rate_limit,
    hash_identifier,
    IP_LIMIT,
    ACCOUNT_IP_LIMIT,
    WINDOW_SECONDS,
)

from app.api.v1.auth import login_user

@pytest.fixture
def request_object():
    return Mock(
        client=Mock(host="192.0.2.10")
    )

@pytest.fixture
def redis_client():
    client = MagicMock()
    client.__enter__.return_value = client
    return client

def test_hash_identifier():
    result = hash_identifier("test@example.com")

    assert len(result) == 64
    assert "test@example.com" not in result

def test_allowed_login(
    request_object,
    redis_client,
):
    redis_client.eval.side_effect = [
        [1, 60],
        [1, 60],
    ]

    with patch(
        "app.services.security.login_rate_limiter.get_redis_client",
        return_value=redis_client,
    ):
        enforce_login_rate_limit(
            request_object,
            "test@example.com",
        )

    assert redis_client.eval.call_count == 2

def test_ip_limit_exceeded(
    request_object,
    redis_client,
):
    redis_client.eval.return_value = [
        IP_LIMIT + 1,
        30,
    ]

    with patch(
        "app.services.security.login_rate_limiter.get_redis_client",
        return_value=redis_client,
    ):
        with pytest.raises(HTTPException) as exc:
            enforce_login_rate_limit(
                request_object,
                "test@example.com",
            )

    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "30"
    assert redis_client.eval.call_count == 1

def test_account_ip_limit_exceeded(
    request_object,
    redis_client,
):
    redis_client.eval.side_effect = [
        [2, 60],
        [ACCOUNT_IP_LIMIT + 1, 45],
    ]

    with patch(
        "app.services.security.login_rate_limiter.get_redis_client",
        return_value=redis_client,
    ):
        with pytest.raises(HTTPException) as exc:
            enforce_login_rate_limit(
                request_object,
                "test@example.com",
            )

    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "45"

def test_redis_failure_is_fail_closed(
    request_object,
    redis_client,
):
    redis_client.eval.side_effect = ConnectionError(
        "Redis unavailable"
    )

    with patch(
        "app.services.security.login_rate_limiter.get_redis_client",
        return_value=redis_client,
    ):
        with pytest.raises(HTTPException) as exc:
            enforce_login_rate_limit(
                request_object,
                "test@example.com",
            )

    assert exc.value.status_code == 503
    assert "Redis unavailable" not in exc.value.detail

def test_email_is_normalized(
    request_object,
    redis_client,
):
    redis_client.eval.return_value = [1, 60]

    with patch(
        "app.services.security.login_rate_limiter.get_redis_client",
        return_value=redis_client,
    ):
        enforce_login_rate_limit(
            request_object,
            " Test@Example.com ",
        )

        enforce_login_rate_limit(
            request_object,
            "test@example.com",
        )

    calls = redis_client.eval.call_args_list

    assert calls[1].args[2] == calls[3].args[2]

def test_keys_do_not_expose_email(
    request_object,
    redis_client,
):
    redis_client.eval.return_value = [1, 60]

    with patch(
        "app.services.security.login_rate_limiter.get_redis_client",
        return_value=redis_client,
    ):
        enforce_login_rate_limit(
            request_object,
            "private@example.com",
        )

    for call in redis_client.eval.call_args_list:
        assert "private@example.com" not in call.args[2]
        assert call.args[3] == WINDOW_SECONDS

def test_rate_limit_prevents_database_access(
    request_object,
):
    db = Mock()

    form = Mock(
        username="test@example.com",
        password="TestPassword123!",
    )

    with patch(
        "app.api.v1.auth.enforce_login_rate_limit",
        side_effect=HTTPException(
            status_code=429,
            detail="Too many attempts",
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            login_user(
                request=request_object,
                form_data=form,
                db=db,
            )

    assert exc.value.status_code == 429
    db.scalar.assert_not_called()