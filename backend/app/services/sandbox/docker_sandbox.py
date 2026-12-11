
from uuid import uuid4

from app.services.sandbox.sandbox_service import (
    SandboxConfigurationError,
    SandboxExecutionError,
    SandboxResult,
)
from app.services.sandbox.streaming_process import (
    StreamingProcessService,
)


class DockerSandbox:

    MAX_OUTPUT_LENGTH = 100000

    def __init__(
        self,
        image: str = "engineos-sandbox:1.0",
        timeout_seconds: int = 30,
        memory_limit: str = "512m",
        cpu_limit: float = 1.0,
    ):

        if not image.strip():
            raise SandboxConfigurationError(
                "Docker image cannot be empty."
            )

        if timeout_seconds <= 0:
            raise SandboxConfigurationError(
                "timeout_seconds must be greater than zero."
            )

        if not memory_limit.strip():
            raise SandboxConfigurationError(
                "memory_limit cannot be empty."
            )

        if cpu_limit <= 0:
            raise SandboxConfigurationError(
                "cpu_limit must be greater than zero."
            )

        self.image = image
        self.timeout_seconds = timeout_seconds
        self.memory_limit = memory_limit
        self.cpu_limit = cpu_limit

        self.process_service = StreamingProcessService(
            max_output_bytes=self.MAX_OUTPUT_LENGTH
        )

    def build_command(
        self,
        command: list[str],
        workspace_path: str,
        container_name: str | None = None,
    ) -> list[str]:

        if not command:
            raise SandboxExecutionError(
                "Sandbox command cannot be empty."
            )

        if not workspace_path.strip():
            raise SandboxExecutionError(
                "Workspace path cannot be empty."
            )

        if "," in workspace_path or "\x00" in workspace_path:
            raise SandboxExecutionError(
                "Workspace path contains invalid characters."
            )

        container_name = (
            container_name
            or f"engineos-{uuid4().hex}"
        )

        return [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--pull",
            "never",
            "--network",
            "none",
            "--memory",
            self.memory_limit,
            "--memory-swap",
            self.memory_limit,
            "--cpus",
            str(self.cpu_limit),
            "--pids-limit",
            "128",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--user",
            "10001:10001",
            "--read-only",
            "--log-driver",
            "none",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,nodev,size=64m",
            "--ulimit",
            "nofile=256:256",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--env",
            "PYTHONUNBUFFERED=1",
            "--env",
            "PYTEST_ADDOPTS=-p no:cacheprovider",
            "--env",
            "HOME=/tmp",
            "--mount",
            (
                f"type=bind,source={workspace_path},"
                "target=/workspace,readonly"
            ),
            "--workdir",
            "/workspace",
            self.image,
            *command,
        ]

    def _normalize_output(self, output) -> str:

        if output is None:
            return ""

        if isinstance(output, bytes):
            output = output.decode(
                "utf-8",
                errors="replace",
            )

        output = str(output)

        if len(output) > self.MAX_OUTPUT_LENGTH:
            output = (
                output[:self.MAX_OUTPUT_LENGTH]
                + "\n[Output truncated]"
            )

        return output

    def _cleanup_container(
        self,
        container_name: str,
    ) -> bool:

        try:

            result = self.process_service.execute(
                command=[
                    "docker",
                    "rm",
                    "-f",
                    container_name,
                ],
                timeout_seconds=10,
            )

            return (
                not result.timed_out
                and (
                    result.exit_code == 0
                    or "No such container" in result.stderr
                )
            )

        except Exception:
            return False

    def execute(
        self,
        command: list[str],
        workspace_path: str,
    ) -> SandboxResult:

        container_name = (
            f"engineos-{uuid4().hex}"
        )

        docker_command = self.build_command(
            command=command,
            workspace_path=workspace_path,
            container_name=container_name,
        )

        try:

            result = self.process_service.execute(
                command=docker_command,
                timeout_seconds=self.timeout_seconds,
            )

        except FileNotFoundError as exc:

            raise SandboxConfigurationError(
                "Docker executable was not found."
            ) from exc

        except Exception as exc:

            cleaned = self._cleanup_container(
                container_name
            )

            message = "Docker sandbox execution failed."

            if not cleaned:
                message += (
                    " Container cleanup could not be confirmed."
                )

            raise SandboxExecutionError(
                message
            ) from exc

        if result.timed_out:

            cleaned = self._cleanup_container(
                container_name
            )

            stderr = result.stderr

            if not cleaned:
                stderr += (
                    "\nWarning: container cleanup "
                    "could not be confirmed."
                )

            return SandboxResult(
                exit_code=124,
                stdout=result.stdout,
                stderr=stderr,
                timed_out=True,
            )

        return SandboxResult(
            exit_code=result.exit_code,
            stdout=result.stdout,
            stderr=result.stderr,
            timed_out=False,
        )
