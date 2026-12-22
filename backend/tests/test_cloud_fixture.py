from contextlib import nullcontext
from unittest.mock import MagicMock
import inspect

import pytest
from vercel.sandbox import sync as sdk

from app.services import execution_service as execution
from app.services.sandbox import cloud_fixture as cloud


@pytest.fixture
def vm(tmp_path, monkeypatch):
    monkeypatch.delenv("ENGINEOS_VALIDATION_KEY", raising=False)
    wid = "a" * 32
    root = tmp_path / wid
    root.mkdir()
    for name in ("calculator.py", "test_calculator.py", "README.md"):
        (root / name).write_text("# sample")
    for key in ("VERCEL_TOKEN", "VERCEL_PROJECT_ID", "VERCEL_TEAM_ID"):
        monkeypatch.setenv(key, "placeholder")
    monkeypatch.setenv("ENGINEOS_VERCEL_WORKSPACE_ID", wid)
    monkeypatch.setattr(cloud, "_expected_path", lambda wid: root)
    box = MagicMock()
    box.__enter__.return_value = box
    create = MagicMock(return_value=box)
    monkeypatch.setattr(sdk, "create_sandbox", create)
    snapshots = MagicMock()
    snapshots.create_snapshot.return_value = nullcontext(root)
    service = execution.RepositoryTestExecutionService(snapshot_service=snapshots)
    return service, root, box, create


@pytest.mark.parametrize("code", [0, 1, 124])
def test_result(vm, code):
    service, root, box, create = vm

    def run(cmd, args, **kwargs):
        inspect.signature(sdk.SyncSandbox.run_command).bind(box, cmd, args, **kwargs)
        if cmd == "timeout":
            kwargs["stdout"].write(b"x" * 40000)
        return MagicMock(returncode=code)

    box.run_command.side_effect = run
    result = service.execute_tests(str(root))
    assert result.passed == (code == 0)
    assert result.timed_out == (code == 124)
    assert len(result.stdout) == 32768
    assert create.call_args.kwargs["destroy"]
    assert box.fs.write_bytes.call_count == 2
    calls = [c[0] for c in box.mock_calls]
    assert calls.index("update_network_policy") < calls.index("fs.write_bytes")
    box.update_network_policy.assert_called_once_with(sdk.NetworkPolicy.deny_all())
    box.__exit__.assert_called_once()


def test_fail_closed(vm):
    service, root, box, create = vm
    box.update_network_policy.side_effect = RuntimeError("private")
    with pytest.raises(cloud.SandboxExecutionError, match="infrastructure"):
        service.execute_tests(str(root))
    box.fs.write_bytes.assert_not_called()
    box.__exit__.assert_called_once()


def test_scope(vm):
    service, root, box, create = vm
    with pytest.raises(cloud.SandboxConfigurationError):
        service.execute_tests(str(root.parent))
    with pytest.raises(cloud.SandboxConfigurationError):
        service.execute_tests(str(root), "--help")
    (root / "extra.py").touch()
    with pytest.raises(cloud.SandboxConfigurationError):
        service.execute_tests(str(root))
    create.assert_not_called()


def test_default_and_injection(monkeypatch):
    monkeypatch.delenv("ENGINEOS_VERCEL_WORKSPACE_ID", raising=False)
    assert isinstance(execution.RepositoryTestExecutionService().sandbox_service,
                      execution.DockerSandbox)
    monkeypatch.setenv("ENGINEOS_VERCEL_WORKSPACE_ID", "")
    injected = MagicMock()
    assert execution.RepositoryTestExecutionService(injected).sandbox_service is injected
