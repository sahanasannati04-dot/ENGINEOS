"""Opt-in live smoke check. No user account, edits or approval operations."""
from hashlib import sha256
import os
import re

# Public fixture at aa49db3a4c2293c2ec62ecc9939e425139d7a165.
BASELINE = {
    "calculator.py": "287c03c2418f6a03c9d7fc8b81fa72cd8d7ab4b93ca6d6602c2ad1b5f3b04296",
    "test_calculator.py": "60d7f2c5f0e2cb7750010fa624d0be0219b97ae3538c417c17a60399d570407f",
}


def claim(label):
    import redis
    from app.core.config import get_settings

    config = get_settings()
    if not config.redis_ssl:
        raise ValueError
    with redis.Redis(host=config.redis_host, port=config.redis_port,
                     db=config.redis_database, password=config.redis_password,
                     ssl=True, ssl_cert_reqs="required", ssl_check_hostname=True,
                     socket_timeout=8, socket_connect_timeout=8) as client:
        return client.set("engineos:validation:probe:" + label, "started",
                          nx=True, ex=86400)


def verify(root, key):
    from app.services.modification.post_modification_pipeline import PostModificationPipeline
    from app.services.sandbox import cloud_bridge

    for name, expected in BASELINE.items():
        path = root / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 65536
                or sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected):
            raise ValueError("Probe requires the original calculator fixture.")
    pipeline = PostModificationPipeline()
    outcome = pipeline.validate_modification(workspace_path=str(root))
    result = pipeline.build_result(outcome)
    check = outcome.validation
    if (not check.passed or check.exit_code != 0 or check.status != "passed"
            or "5 passed" not in check.stdout or result["next_action"] != "complete"):
        raise RuntimeError("Unexpected positive control")
    print("ENGINEOS validation pipeline passed all 5 fixture tests", flush=True)
    # An unrelated, deliberately failing assertion in a fresh disposable VM.
    negative = cloud_bridge.execute({
        "calculator.py": b"def power(a, b): return a ** b\n",
        "test_calculator.py": (b"from calculator import power\n"
                               b"def test_control(): assert power(2, 3) == 9\n"),
    }, key)
    if negative.timed_out or negative.exit_code != 1 or "1 failed" not in negative.stdout:
        raise RuntimeError("Unexpected negative control")
    print("ENGINEOS validation detected expected failure (exit 1). Probe complete", flush=True)


def run():
    stage = "configuration"
    try:
        label = os.getenv("ENGINEOS_VALIDATION_PROBE", "")
        wid = os.getenv("ENGINEOS_VERCEL_WORKSPACE_ID", "")
        key = os.getenv("ENGINEOS_VALIDATION_KEY", "")
        if (not re.fullmatch("[a-z0-9-]{6,32}", label)
                or not re.fullmatch("[a-f0-9]{32}", wid)
                or not re.fullmatch("[a-f0-9]{64}", key)):
            return
        stage = "claim"
        if not claim(label):
            return
        print("ENGINEOS validation starting read-only probe", flush=True)
        stage = "workspace"
        from app.services.sandbox.cloud_fixture import _expected_path, CloudFixture
        root = _expected_path(wid)
        CloudFixture.check_workspace(root, wid)
        stage = "pipeline"
        verify(root, key)
    except Exception as exc:
        status = re.search(r"HTTP [0-9]{3}", str(exc))
        print("ENGINEOS validation probe stopped", stage, type(exc).__name__,
              status.group() if status else "", flush=True)
