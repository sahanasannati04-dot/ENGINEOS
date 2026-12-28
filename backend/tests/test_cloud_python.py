"""Cloud contract and release checks use only disposable records and fake transports."""
import asyncio
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

from fastapi import HTTPException
import pytest
from vercel.sandbox import sync as sdk

from app.api.v1 import repositories
from app.models.repository import Repository, utc_now_naive
from app.services.repository import revisions
from app.services.sandbox import cloud_bridge, cloud_python
from app.services.sandbox.sandbox_service import SandboxConfigurationError
import render_restore as rr

BACKEND = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("validate_cloud", BACKEND.parent / "frontend/api/validate.py")
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)
KEY = "ab" * 32
WID = "f" * 32
DATA = {"sample/__init__.py": b"", "sample/lib.py": b"value = 3",
        "tests/test_sample.py": b"def test_one(): assert True"}


def test_approval_recovery_workflow():
    result = subprocess.run([sys.executable, "verify_release.py", "--offline"],
                            cwd=BACKEND, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS offline" in result.stdout


@pytest.mark.parametrize("target", [None, "tests", "tests/test_sample.py::test_one"])
def test_signed_project_round_trip(monkeypatch, target):
    monkeypatch.setenv("ENGINEOS_VALIDATION_KEY", KEY)
    raw, headers = cloud_bridge.signed_request(DATA, KEY, target=target, multi=True)
    assert api.authenticate(headers, raw)
    data, test = api.unpack_project(json.loads(raw))
    assert data == DATA and test == target
    box = MagicMock()
    box.__enter__.return_value = box
    box.run_command.return_value.returncode = 0
    monkeypatch.setattr(sdk, "create_sandbox", lambda **kw: box)
    assert api.run(data, test)["exit_code"] == 0
    calls = [x[0] for x in box.mock_calls]
    assert calls.index("update_network_policy") < calls.index("fs.write_bytes")
    assert box.fs.write_bytes.call_count == len(DATA)
    assert box.run_command.call_args.args[1][-1] == (target or "--")
    box.__exit__.assert_called_once()


@pytest.mark.parametrize("name", ["../bad.py", "/home/test.py", ".env.py", "secrets/key.py",
                                  "tests/.hidden.py", "-q.py", "a\\b.py", "x.txt", "a//b.py"])
def test_reject_paths_at_both_ends(name):
    for check in (cloud_python.validate_files, api.validate_files):
        with pytest.raises(ValueError):
            check({name: b""}, None)


@pytest.mark.parametrize("target", ["-q", "@args", "tests/../src", "missing.py",
                                    "tests/test_sample.py::-s", "tests/test_sample.py::"])
def test_reject_bad_target(target):
    for check in (cloud_python.validate_files, api.validate_files):
        with pytest.raises(ValueError):
            check(DATA, target)


def test_snapshot_limits():
    for check in (cloud_python.validate_files, api.validate_files):
        for data in [{}, {"a.py": b"\0"}, {"a.py": b"x"*262145},
                     {f"p{i}.py": b"x"*220000 for i in range(5)},
                     {f"p{i}.py": b"" for i in range(101)}]:
            with pytest.raises(ValueError):
                check(data, None)


def test_cloud_quota(monkeypatch):
    store = MagicMock()
    pipe = store.return_value.__enter__.return_value.pipeline.return_value.__enter__.return_value
    pipe.incr.return_value.expire.return_value.execute.side_effect = [[1, 1], [37, 1]]
    monkeypatch.setattr(revisions, "client", store)
    with pytest.raises(SandboxConfigurationError):
        cloud_python.reserve_run(WID)


def test_revision_pin_binds_checkout_and_rejects_tamper(monkeypatch, tmp_path):
    monkeypatch.setenv("ENGINEOS_VALIDATION_KEY", KEY)
    store = MagicMock()
    redis = store.return_value.__enter__.return_value
    monkeypatch.setattr(revisions, "client", store)
    monkeypatch.setattr(rr, "git", lambda *a, **kw: "f"*40)
    restore = Mock()
    monkeypatch.setattr(rr, "restore", restore)
    repo = SimpleNamespace(workspace_id=WID, id=5, default_branch="main",
                           url="https://github.com/example/project.git")
    revisions.remember(repo, tmp_path / WID)
    _, payload = redis.set.call_args.args
    for name, raw in [(WID, payload + b"x"), ("d"*32, payload), (WID, None)]:
        redis.get.return_value = raw
        revisions.recover(tmp_path / name)
    restore.assert_not_called()
    redis.get.return_value = payload
    revisions.recover(tmp_path / WID)
    assert restore.call_args.args[:4] == (5, repo.url, "main", "f"*40)
    assert restore.call_args.kwargs["pinned"] is True


def test_replay_nested_approved_edits_and_refuse_replay_conflicts(tmp_path):
    db = Mock()
    db.execute.return_value = [
        ("src/math.py", "validated", "", "x=1", "x=1", True, 1, 2, None),
        ("src/math.py", "applied", "x=1", "x=2", "x=2", False, 3, 4, None),
    ]
    rr.recover_fixture(db, str, 22, tmp_path, python_project=True)
    with pytest.raises(rr.Refused):
        rr.recover_fixture(db, str, 22, tmp_path, python_project=True)
    assert (tmp_path / "src/math.py").read_text() == "x=2"


@pytest.mark.parametrize("status,age,code", [
    ("ready", 20, 409), ("analyzing", 20, 409), ("pending", 1, 409),
    ("pending", 15, 200), ("failed", 1, 200), ("missing", 20, 404),
])
def test_retry_stalled_jobs_only(monkeypatch, status, age, code):
    enqueue = AsyncMock()
    monkeypatch.setattr(repositories, "enqueue_repository_ingestion", enqueue)
    db = Mock()
    repo = Repository(id=1, status=status, updated_at=utc_now_naive()-timedelta(minutes=age))
    db.scalar.return_value = repo if status != "missing" else None
    action = repositories.retry_repository(1, SimpleNamespace(id=1), db)
    if code == 200:
        assert asyncio.run(action).status == "pending"
        enqueue.assert_awaited_once_with(repository_id=1)
        db.commit.assert_called_once()
    else:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(action)
        assert exc.value.status_code == code
        enqueue.assert_not_awaited()
