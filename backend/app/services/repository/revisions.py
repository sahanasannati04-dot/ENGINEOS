"""Signed Git revision pins for ephemeral Render storage. Never store source in Redis."""
import hmac
import json
import logging
import os
from pathlib import Path
import re
from types import SimpleNamespace

from app.services.repository.url_security import validate_repository_url

PREFIX = "engineos:revision:v1:"


def enabled():
    return os.environ.get("ENGINEOS_PYTHON_CLOUD") == "1"


def client():
    import redis
    from app.core.config import get_settings
    config = get_settings()
    if not config.redis_ssl:
        raise ValueError("TLS required for cloud state.")
    return redis.Redis(host=config.redis_host, port=config.redis_port,
                       db=config.redis_database, password=config.redis_password,
                       ssl=True, ssl_cert_reqs="required", ssl_check_hostname=True,
                       socket_timeout=6, socket_connect_timeout=6)


def sign(payload):
    key = os.environ["ENGINEOS_VALIDATION_KEY"]
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid revision key")
    return hmac.digest(key.encode(), PREFIX.encode() + payload, "sha256")


def remember(repository, root):
    from render_restore import git
    wid = repository.workspace_id
    if Path(root).name != wid or not re.fullmatch("[a-f0-9]{32}", wid):
        raise ValueError("Unexpected checkout")
    revision = git("rev-parse", "--verify", "HEAD", cwd=root)
    url = validate_repository_url(repository.url)
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Unexpected revision")
    payload = json.dumps([wid, repository.id, url, repository.default_branch, revision]).encode()
    with client() as store:
        store.set(PREFIX + wid, sign(payload) + payload)


def recover(path):
    from app.db.session import engine
    from app.services.repository_intelligence.chunker import chunk_repository
    from render_restore import restore
    from sqlalchemy import text

    wid = path.name
    try:
        with client() as store:
            raw = store.get(PREFIX + wid)
        if not raw or len(raw) > 4096 or not hmac.compare_digest(raw[:32], sign(raw[32:])):
            return
        saved, rid, url, branch, rev = json.loads(raw[32:])
        if (saved != wid or not re.fullmatch(r"[a-f0-9]{40}", rev)
                or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", branch)):
            return
        validate_repository_url(url)

        def target(expected):
            if expected != wid:
                raise ValueError("Workspace changed")
            return path

        restore(rid, url, branch, rev, engine, text,
                SimpleNamespace(get_workspace_path=target), chunk_repository,
                pinned=True)
    except Exception as exc:
        logging.getLogger(__name__).warning("Checkout recovery declined (%s)", type(exc).__name__)


def forget(wid):
    # Once the database row is gone, even a lingering pin cannot restore it.
    try:
        with client() as store:
            store.delete(PREFIX + wid)
    except Exception as exc:
        logging.getLogger(__name__).warning("Pin cleanup failed (%s)", type(exc).__name__)
