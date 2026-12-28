"""Send validated Python files to our fixed production function."""
import base64
import hmac
import json
import re
import secrets
import time

import httpx

from app.services.sandbox.sandbox_service import (
    SandboxConfigurationError, SandboxExecutionError, SandboxResult,
)

ENDPOINT = "https://engineos.vercel.app/api/validate"


def signed_request(data, key, *, target=None, multi=False):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise SandboxConfigurationError("Invalid validation key.")
    names = sorted(data) if multi else ("calculator.py", "test_calculator.py")
    files = {n: base64.b64encode(data[n]).decode("ascii") for n in names}
    payload = {"version": 2, "target": target, "files": files} if multi else files
    body = json.dumps(payload, separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    nonce = secrets.token_hex(16)
    signature = hmac.digest(
        key.encode(), f"engineos.validate.v1.{stamp}.{nonce}.".encode() + body,
        "sha256",
    ).hex()
    return body, {"Content-Type": "application/json", "X-Engineos-Time": stamp,
                  "X-Engineos-Nonce": nonce, "X-Engineos-Signature": signature}


def execute(data, key, *, target=None, multi=False):
    body, headers = signed_request(data, key, target=target, multi=multi)
    try:
        with httpx.stream("POST", ENDPOINT, content=body, headers=headers,
                          timeout=httpx.Timeout(110, connect=10), trust_env=False,
                          follow_redirects=False) as response:
            if response.status_code != 200:
                raise SandboxExecutionError(
                    f"Cloud validation unavailable (HTTP {response.status_code}).")
            raw = bytearray()
            for chunk in response.iter_bytes(16384):
                raw.extend(chunk)
                if len(raw) > 400_000:
                    raise ValueError
        result = json.loads(raw)
        code = result["exit_code"]
        if (type(code) is not int or code not in (0, 1, 2, 3, 4, 5, 124)
                or any(type(result[k]) is not str or len(result[k]) > 32768
                       for k in ("stdout", "stderr"))):
            raise ValueError
        return SandboxResult(exit_code=code, stdout=result["stdout"],
                             stderr=result["stderr"], timed_out=code == 124)
    except SandboxExecutionError:
        raise
    except Exception:
        raise SandboxExecutionError("Cloud validation could not be verified.") from None
