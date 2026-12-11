
from unittest.mock import patch

import pytest

from app.services.sandbox.docker_sandbox import (
    DockerSandbox,
)
from app.services.sandbox.sandbox_service import (
    SandboxConfigurationError,
    SandboxExecutionError,
)
from app.services.sandbox.streaming_process import (
    StreamingProcessResult,
)


def test_build_command_contains_security_restrictions():

    sandbox = DockerSandbox()

    command = sandbox.build_command(
        command=["python", "-m", "pytest"],
        workspace_path="C:\\workspace\\repo",
    )

    assert command[:2] == ["docker", "run"]

    assert "--rm" in command
    assert "--network" in command
    assert "none" in command
    assert "--memory" in command
    assert "512m" in command
    assert "--cpus" in command
    assert "1.0" in command
    assert "--read-only" in command
    assert "--tmpfs" in command
    assert "--mount" in command
    assert "--workdir" in command

    assert "python" in command
    assert "-m" in command
    assert "pytest" in command


def test_build_command_rejects_empty_command():

    sandbox = DockerSandbox()

    with pytest.raises(
        SandboxExecutionError,
        match="Sandbox command cannot be empty.",
    ):
        sandbox.build_command(
            command=[],
            workspace_path="workspace",
        )


def test_build_command_rejects_empty_workspace():

    sandbox = DockerSandbox()

    with pytest.raises(
        SandboxExecutionError,
        match="Workspace path cannot be empty.",
    ):
        sandbox.build_command(
            command=["python", "--version"],
            workspace_path="",
        )


def test_docker_sandbox_rejects_empty_image():

    with pytest.raises(
        SandboxConfigurationError,
        match="Docker image cannot be empty.",
    ):
        DockerSandbox(image="")


def test_docker_sandbox_rejects_invalid_timeout():

    with pytest.raises(
        SandboxConfigurationError,
        match="timeout_seconds must be greater than zero.",
    ):
        DockerSandbox(timeout_seconds=0)


def test_docker_sandbox_rejects_empty_memory_limit():

    with pytest.raises(
        SandboxConfigurationError,
        match="memory_limit cannot be empty.",
    ):
        DockerSandbox(memory_limit="")


def test_docker_sandbox_rejects_invalid_cpu_limit():

    with pytest.raises(
        SandboxConfigurationError,
        match="cpu_limit must be greater than zero.",
    ):
        DockerSandbox(cpu_limit=0)


def test_execute_returns_success_result():

    sandbox = DockerSandbox()

    process_result = StreamingProcessResult(
        exit_code=0,
        stdout="5 passed",
        stderr="",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        return_value=process_result,
    ) as mock_execute:

        result = sandbox.execute(
            command=["python", "-m", "pytest"],
            workspace_path="workspace",
        )

    assert result.exit_code == 0
    assert result.stdout == "5 passed"
    assert result.stderr == ""
    assert result.timed_out is False

    mock_execute.assert_called_once()


def test_execute_returns_failed_result():

    sandbox = DockerSandbox()

    process_result = StreamingProcessResult(
        exit_code=1,
        stdout="",
        stderr="AssertionError",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        return_value=process_result,
    ):

        result = sandbox.execute(
            command=["python", "-m", "pytest"],
            workspace_path="workspace",
        )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "AssertionError"
    assert result.timed_out is False


def test_execute_returns_timeout_result():

    sandbox = DockerSandbox()

    timeout_result = StreamingProcessResult(
        exit_code=124,
        stdout="partial output",
        stderr="timeout",
        timed_out=True,
    )

    cleanup_result = StreamingProcessResult(
        exit_code=0,
        stdout="removed",
        stderr="",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        side_effect=[
            timeout_result,
            cleanup_result,
        ],
    ) as mock_execute:

        result = sandbox.execute(
            command=["python", "-m", "pytest"],
            workspace_path="workspace",
        )

    assert result.exit_code == 124
    assert result.stdout == "partial output"
    assert result.stderr == "timeout"
    assert result.timed_out is True

    assert mock_execute.call_count == 2

    run_command = (
        mock_execute.call_args_list[0]
        .kwargs["command"]
    )

    cleanup_command = (
        mock_execute.call_args_list[1]
        .kwargs["command"]
    )

    container_name = run_command[
        run_command.index("--name") + 1
    ]

    assert cleanup_command == [
        "docker",
        "rm",
        "-f",
        container_name,
    ]


def test_execute_raises_configuration_error_when_docker_missing():

    sandbox = DockerSandbox()

    with patch.object(
        sandbox.process_service,
        "execute",
        side_effect=FileNotFoundError(),
    ):

        with pytest.raises(
            SandboxConfigurationError,
            match="Docker executable was not found.",
        ):

            sandbox.execute(
                command=["python", "--version"],
                workspace_path="workspace",
            )


def test_hardened_container_security():

    sandbox = DockerSandbox()

    command = sandbox.build_command(
        command=["python", "-m", "pytest"],
        workspace_path="workspace",
    )

    assert "engineos-sandbox:1.0" in command

    restrictions = {
        "--network": "none",
        "--cap-drop": "ALL",
        "--security-opt": "no-new-privileges:true",
        "--user": "10001:10001",
        "--pids-limit": "128",
        "--memory-swap": "512m",
        "--pull": "never",
        "--log-driver": "none",
    }

    for flag, expected in restrictions.items():

        assert command[
            command.index(flag) + 1
        ] == expected

    assert "--read-only" in command

    mount = command[
        command.index("--mount") + 1
    ]

    assert mount.endswith("readonly")


def test_unique_container_names():

    sandbox = DockerSandbox()

    first = sandbox.build_command(
        ["python", "--version"],
        "workspace",
    )

    second = sandbox.build_command(
        ["python", "--version"],
        "workspace",
    )

    assert first[first.index("--name") + 1] != (
        second[second.index("--name") + 1]
    )


def test_large_output_is_truncated():

    sandbox = DockerSandbox()

    output = "x" * 200000

    result = sandbox._normalize_output(output)

    assert result.endswith("[Output truncated]")
    assert len(result) < len(output)


def test_timeout_cleanup_failure_is_reported():

    sandbox = DockerSandbox()

    timeout_result = StreamingProcessResult(
        exit_code=124,
        stdout="",
        stderr="",
        timed_out=True,
    )

    cleanup_result = StreamingProcessResult(
        exit_code=1,
        stdout="",
        stderr="Cleanup failed",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        side_effect=[
            timeout_result,
            cleanup_result,
        ],
    ):

        result = sandbox.execute(
            command=["python", "--version"],
            workspace_path="workspace",
        )

    assert result.timed_out is True
    assert result.exit_code == 124

    assert "cleanup could not be confirmed" in (
        result.stderr
    )


def test_mount_option_injection_rejected():

    sandbox = DockerSandbox()

    with pytest.raises(SandboxExecutionError):

        sandbox.build_command(
            ["python", "--version"],
            "workspace,readonly=false",
        )


def test_streaming_output_limit_is_configured():

    sandbox = DockerSandbox()

    assert (
        sandbox.process_service.max_output_bytes
        == 100000
    )


def test_streaming_output_is_preserved():

    sandbox = DockerSandbox()

    process_result = StreamingProcessResult(
        exit_code=0,
        stdout="x" * 100000 + "\n[Output truncated]",
        stderr="",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        return_value=process_result,
    ):

        result = sandbox.execute(
            command=["python", "--version"],
            workspace_path="workspace",
        )

    assert result.stdout.endswith(
        "[Output truncated]"
    )

    assert len(result.stdout) < 100100


def test_execution_error_triggers_cleanup():

    sandbox = DockerSandbox()

    cleanup_result = StreamingProcessResult(
        exit_code=0,
        stdout="removed",
        stderr="",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        side_effect=[
            SandboxExecutionError(
                "Output capture failed."
            ),
            cleanup_result,
        ],
    ) as mock_execute:

        with pytest.raises(
            SandboxExecutionError,
            match="Docker sandbox execution failed.",
        ):

            sandbox.execute(
                command=["python", "--version"],
                workspace_path="workspace",
            )

    assert mock_execute.call_count == 2


def test_cleanup_accepts_already_removed_container():

    sandbox = DockerSandbox()

    cleanup_result = StreamingProcessResult(
        exit_code=1,
        stdout="",
        stderr="Error: No such container",
        timed_out=False,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        return_value=cleanup_result,
    ):

        assert sandbox._cleanup_container(
            "engineos-example"
        ) is True


def test_cleanup_timeout_returns_false():

    sandbox = DockerSandbox()

    cleanup_result = StreamingProcessResult(
        exit_code=124,
        stdout="",
        stderr="",
        timed_out=True,
    )

    with patch.object(
        sandbox.process_service,
        "execute",
        return_value=cleanup_result,
    ):

        assert sandbox._cleanup_container(
            "engineos-example"
        ) is False
