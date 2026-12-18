
import hashlib

from fastapi import HTTPException, Request
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings

IP_LIMIT = 10
ACCOUNT_IP_LIMIT = 5
WINDOW_SECONDS = 60

RATE_LIMIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])

if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

local ttl = redis.call('TTL', KEYS[1])

if ttl < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end

return {count, ttl}
"""

def get_redis_client():
    settings = get_settings()

    return Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_database,
        password=settings.redis_password or None,
        ssl=settings.redis_ssl,
        ssl_cert_reqs="required",
        ssl_check_hostname=settings.redis_ssl,
        socket_connect_timeout=2,
        socket_timeout=2,
    )

def hash_identifier(value: str) -> str:
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()

def enforce_counter(client, key: str, limit: int):
    count, ttl = client.eval(
        RATE_LIMIT_SCRIPT,
        1,
        key,
        WINDOW_SECONDS,
    )

    if int(count) > limit:
        raise HTTPException(
            status_code=429,
            detail=(
                "Too many login attempts. "
                "Please try again later."
            ),
            headers={
                "Retry-After": str(max(1, int(ttl)))
            },
        )

def enforce_login_rate_limit(
    request: Request,
    email: str,
):
    ip_address = (
        request.client.host
        if request.client
        else "unknown"
    )

    normalized_email = email.strip().casefold()

    ip_key = (
        "engineos:auth:login:ip:"
        + hash_identifier(ip_address)
    )

    account_key = (
        "engineos:auth:login:account-ip:"
        + hash_identifier(
            normalized_email + "|" + ip_address
        )
    )

    try:
        with get_redis_client() as client:
            enforce_counter(
                client,
                ip_key,
                IP_LIMIT,
            )

            enforce_counter(
                client,
                account_key,
                ACCOUNT_IP_LIMIT,
            )

    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Authentication is temporarily unavailable. "
                "Please try again later."
            ),
        ) from exc