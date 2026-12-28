"""Authenticated, disposable Python test environments. No shell commands."""
import base64
import binascii
import hmac
from http.server import BaseHTTPRequestHandler
import io
import json
import os
import re
import threading
import time

FILES = ("calculator.py", "test_calculator.py")
MAX_BODY = 1_500_000
_seen = {}
_lock = threading.Lock()


def authenticate(headers, body):
    key = os.getenv("ENGINEOS_VALIDATION_KEY", "")
    stamp = headers.get("X-Engineos-Time", "")
    nonce = headers.get("X-Engineos-Nonce", "")
    signature = headers.get("X-Engineos-Signature", "")
    if (not re.fullmatch("[0-9a-f]{64}", key)
            or not re.fullmatch("[0-9]{10}", stamp)
            or not re.fullmatch("[0-9a-f]{32}", nonce)
            or not re.fullmatch("[0-9a-f]{64}", signature)):
        return False
    now = int(time.time())
    if abs(now - int(stamp)) > 45:
        return False
    message = f"engineos.validate.v1.{stamp}.{nonce}.".encode() + body
    digest = hmac.digest(key.encode(), message, "sha256").hex()
    if not hmac.compare_digest(digest, signature):
        return False
    # Bound duplicate deliveries within a warm instance. Requests use TLS.
    with _lock:
        for old in list(_seen):
            if _seen[old] < now:
                del _seen[old]
        if nonce in _seen or len(_seen) >= 256:
            return False
        _seen[nonce] = int(stamp) + 45
    return True


def validate_files(files, target):
    if not 1 <= len(files) <= 100 or sum(map(len, files.values())) > 1_048_576:
        raise ValueError("Cloud validation accepts 1–100 Python files up to 1 MiB total.")
    for name, content in files.items():
        parts = name.split("/")
        if (len(name) > 200 or len(parts) > 12 or not name.endswith(".py")
                or len(content) > 262144 or b"\0" in content
                or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}", p)
                       or p.lower().split(".")[0] in {"credentials", "secrets", "private_key"}
                       for p in parts)):
            raise ValueError("Unsupported Python source path or size.")
    if target is not None:
        if not isinstance(target, str) or len(target) > 400:
            raise ValueError("Invalid test target.")
        path, *nodes = target.split("::")
        directory = not nodes and any(n.startswith(path + "/") for n in files)
        if ((path not in files and not directory)
                or any(not re.fullmatch(r"[a-zA-Z_]\w*", node) for node in nodes)):
            raise ValueError("Unknown test target.")


def unpack_project(payload):
    if (type(payload) is not dict or set(payload) != {"version", "target", "files"}
            or payload["version"] != 2 or type(payload["files"]) is not dict
            or not 1 <= len(payload["files"]) <= 100):
        raise ValueError
    data = {}
    for name, encoded in payload["files"].items():
        if not isinstance(encoded, str):
            raise ValueError
        data[name] = base64.b64decode(encoded, validate=True)
    validate_files(data, payload["target"])
    return data, payload["target"]


def unpack(body):
    files = json.loads(body)
    if type(files) is not dict or set(files) != set(FILES):
        raise ValueError
    result = {}
    for name in FILES:
        if not isinstance(files[name], str):
            raise ValueError
        content = base64.b64decode(files[name], validate=True)
        if not 0 < len(content) <= 65536:
            raise ValueError
        result[name] = content
    return result


class _Output(io.BytesIO):
    def write(self, data):
        super().write(data[:max(0, 32768 - self.tell())])
        return len(data)


def run(data, target="test_calculator.py"):
    from vercel.sandbox import sync as sdk
    policy = sdk.NetworkPolicy.custom(
        allow={"pypi.org": (), "files.pythonhosted.org": ()})
    python = "/tmp/testenv/bin/python"
    stage = "create"
    try:
        with sdk.create_sandbox(
            image="vercel/sandbox/python:3.14", execution_time_limit=90,
            resources=sdk.SandboxResources(vcpus=1),
            persistent=False, destroy=True, network_policy=policy,
        ) as box:
            stage = "prepare"
            box.run_command("python3", ["-m", "venv", "/tmp/testenv"], check=True)
            box.run_command(python, [
                "-m", "pip", "install", "--disable-pip-version-check",
                "--only-binary=:all:", "-q", "pytest==8.4.2",
            ], check=True)
            box.run_command("mkdir", ["/tmp/fixture"], check=True)
            stage = "isolate"
            box.update_network_policy(sdk.NetworkPolicy.deny_all())
            stage = "upload"
            parents = sorted({"/tmp/fixture/" + n.rsplit("/", 1)[0]
                              for n in data if "/" in n})
            if parents:
                box.run_command("mkdir", ["-p", "--", *parents], check=True)
            for name in data:
                box.fs.write_bytes("/tmp/fixture/" + name, data[name])
            out, err = _Output(), _Output()
            stage = "test"
            result = box.run_command(
                "timeout", ["-k", "2s", "30s", python, "-m", "pytest",
                            "-q", "--", *([target] if target else [])],
                cwd="/tmp/fixture", kill_after=36, stdout=out, stderr=err,
                check=False,
            )
            code = result.returncode
            if type(code) is not int or code not in (0, 1, 2, 3, 4, 5, 124):
                raise RuntimeError
            stage = "cleanup"
        return {"exit_code": code, "stdout": out.getvalue().decode(errors="replace"),
                "stderr": err.getvalue().decode(errors="replace")}
    except Exception as exc:
        print("Validation infrastructure error", stage, type(exc).__name__, flush=True)
        raise


class handler(BaseHTTPRequestHandler):
    def reply(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        # No requests for code or credentials are accepted through GET.
        self.reply(405, {"error": "POST required"})

    def do_POST(self):
        length = self.headers.get("Content-Length", "")
        if (not re.fullmatch("[0-9]{1,7}", length)
                or not 1 <= int(length) <= MAX_BODY):
            return self.reply(413, {"error": "invalid length"})
        raw = self.rfile.read(int(length))
        if len(raw) != int(length) or not authenticate(self.headers, raw):
            return self.reply(403, {"error": "forbidden"})
        try:
            payload = json.loads(raw)
            multi = isinstance(payload, dict) and "version" in payload
            if multi:
                files, target = unpack_project(payload)
            else:
                files = unpack(raw)
        except (ValueError, TypeError, binascii.Error, RecursionError):
            return self.reply(400, {"error": "invalid fixture"})
        try:
            outcome = run(files, target) if multi else run(files)
        except Exception:
            return self.reply(503, {"error": "sandbox unavailable"})
        self.reply(200, outcome)
