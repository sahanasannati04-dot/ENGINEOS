
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.services.execution_service import (
    RepositoryTestExecutionService,
)
from app.services.sandbox.sandbox_service import (
    SandboxConfigurationError,
    SandboxExecutionError,
    SandboxResult,
)


def test_build_test_command_without_target():
    service = RepositoryTestExecutionService()

    command = service.build_test_command()

    assert command == [
        "python",
        "-m",
        "pytest",
    ]


def test_build_test_command_with_target():
    service = RepositoryTestExecutionService()

    command = service.build_test_command(
        test_target="tests/test_example.py",
    )

    assert command == [
        "python",
        "-m",
        "pytest",
        "tests/test_example.py",
    ]


def test_execute_tests_returns_passed_result(tmp_path):
    sandbox = Mock()

    sandbox.execute.return_value = SandboxResult(
        exit_code=0,
        stdout="5 passed",
        stderr="",
        timed_out=False,
    )

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    result = service.execute_tests(
        workspace_path=str(tmp_path),
    )

    assert result.command == [
        "python",
        "-m",
        "pytest",
    ]

    assert result.exit_code == 0
    assert result.stdout == "5 passed"
    assert result.stderr == ""
    assert result.passed is True
    assert result.timed_out is False

    sandbox.execute.assert_called_once()

    arguments = sandbox.execute.call_args.kwargs

    assert arguments["command"] == [
        "python",
        "-m",
        "pytest",
    ]

    snapshot_path = Path(
        arguments["workspace_path"]
    )

    assert snapshot_path != tmp_path
    assert not snapshot_path.exists()


def test_execute_tests_returns_failed_result(tmp_path):
    sandbox = Mock()

    sandbox.execute.return_value = SandboxResult(
        exit_code=1,
        stdout="2 failed",
        stderr="AssertionError",
        timed_out=False,
    )

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    result = service.execute_tests(
        workspace_path=str(tmp_path),
        test_target="tests/test_example.py",
    )

    assert result.exit_code == 1
    assert result.stdout == "2 failed"
    assert result.stderr == "AssertionError"
    assert result.passed is False
    assert result.timed_out is False

    assert result.command == [
        "python",
        "-m",
        "pytest",
        "tests/test_example.py",
    ]


def test_execute_tests_returns_timeout_result(tmp_path):
    sandbox = Mock()

    sandbox.execute.return_value = SandboxResult(
        exit_code=124,
        stdout="",
        stderr="Execution timed out",
        timed_out=True,
    )

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    result = service.execute_tests(
        workspace_path=str(tmp_path),
    )

    assert result.exit_code == 124
    assert result.passed is False
    assert result.timed_out is True

    snapshot_path = Path(
        sandbox.execute.call_args.kwargs[
            "workspace_path"
        ]
    )

    assert not snapshot_path.exists()


def test_execute_tests_propagates_sandbox_errors(tmp_path):
    sandbox = Mock()

    sandbox.execute.side_effect = SandboxConfigurationError(
        "Docker sandbox runtime is not available."
    )

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    with pytest.raises(
        SandboxConfigurationError,
        match="Docker sandbox runtime is not available.",
    ):
        service.execute_tests(
            workspace_path=str(tmp_path),
        )

    snapshot_path = Path(
        sandbox.execute.call_args.kwargs[
            "workspace_path"
        ]
    )

    assert not snapshot_path.exists()


def test_execution_uses_sanitized_snapshot(tmp_path):
    sandbox = Mock()

    (tmp_path / "app.py").write_text(
        "value = 10",
        encoding="utf-8",
    )

    (tmp_path / ".env").write_text(
        "SECRET=dummy-secret",
        encoding="utf-8",
    )

    (tmp_path / "private.pem").write_text(
        "dummy-private-key",
        encoding="utf-8",
    )

    git_directory = tmp_path / ".git"
    git_directory.mkdir()

    captured = {}

    def fake_execute(command, workspace_path):

        snapshot = Path(workspace_path)

        captured["snapshot"] = snapshot

        assert snapshot.exists()
        assert snapshot != tmp_path

        assert (snapshot / "app.py").is_file()
        assert not (snapshot / ".env").exists()
        assert not (snapshot / "private.pem").exists()
        assert not (snapshot / ".git").exists()

        return SandboxResult(
            exit_code=0,
            stdout="1 passed",
            stderr="",
            timed_out=False,
        )

    sandbox.execute.side_effect = fake_execute

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    result = service.execute_tests(
        workspace_path=str(tmp_path),
    )

    assert result.passed is True

    assert not captured["snapshot"].exists()

    assert (tmp_path / ".env").exists()
    assert (tmp_path / "private.pem").exists()
    assert (tmp_path / ".git").exists()


def test_execution_rejects_missing_workspace(tmp_path):
    sandbox = Mock()

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    with pytest.raises(
        SandboxExecutionError,
        match="does not exist",
    ):

        service.execute_tests(
            workspace_path=str(
                tmp_path / "missing"
            ),
        )

    sandbox.execute.assert_not_called()


def test_snapshot_failure_prevents_execution(tmp_path):
    sandbox = Mock()
    snapshot_service = Mock()

    snapshot_service.create_snapshot.side_effect = (
        SandboxExecutionError(
            "Snapshot size limit exceeded."
        )
    )

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
        snapshot_service=snapshot_service,
    )

    with pytest.raises(
        SandboxExecutionError,
        match="Snapshot size limit exceeded.",
    ):

        service.execute_tests(
            workspace_path=str(tmp_path),
        )

    sandbox.execute.assert_not_called()


def test_timed_out_execution_is_never_passed(tmp_path):
    sandbox = Mock()

    sandbox.execute.return_value = SandboxResult(
        exit_code=0,
        stdout="",
        stderr="Execution timed out",
        timed_out=True,
    )

    service = RepositoryTestExecutionService(
        sandbox_service=sandbox,
    )

    result = service.execute_tests(
        workspace_path=str(tmp_path),
    )

    assert result.passed is False
    assert result.timed_out is True
