
from dataclasses import dataclass
import os
from pathlib import Path

from app.services.sandbox.cloud_python import CloudPython

from app.services.sandbox.cloud_fixture import CloudFixture

from app.services.sandbox.docker_sandbox import (
    DockerSandbox,
)
from app.services.sandbox.sandbox_service import (
    SandboxResult,
)
from app.services.sandbox.snapshot_service import (
    RepositorySnapshotService,
)


@dataclass
class TestExecutionResult:
    """
    Structured result of repository test execution.
    """

    command: list[str]
    exit_code: int
    stdout: str
    stderr: str
    passed: bool
    timed_out: bool


class RepositoryTestExecutionService:
    """
    Executes repository tests using an isolated snapshot.
    """

    def __init__(
        self,
        sandbox_service: DockerSandbox | None = None,
        snapshot_service: RepositorySnapshotService | None = None,
    ):

        self.cloud_id = os.environ.get('ENGINEOS_VERCEL_WORKSPACE_ID') if sandbox_service is None else None
        self.sandbox_service = (
            sandbox_service
            if sandbox_service is not None
            else (CloudFixture() if self.cloud_id else DockerSandbox())
        )

        self.python_cloud = sandbox_service is None and os.getenv("ENGINEOS_PYTHON_CLOUD") == "1"
        if self.python_cloud:
            self.sandbox_service = CloudPython()

        self.snapshot_service = (
            snapshot_service
            if snapshot_service is not None
            else RepositorySnapshotService()
        )

    def build_test_command(
        self,
        test_target: str | None = None,
    ) -> list[str]:

        command = [
            "python",
            "-m",
            "pytest",
        ]

        if test_target:
            command.append(test_target)

        return command

    def execute_tests(
        self,
        workspace_path: str,
        test_target: str | None = None,
    ) -> TestExecutionResult:

        command = self.build_test_command(
            test_target=test_target,
        )

        if self.python_cloud:
            self.sandbox_service.check_workspace(workspace_path, Path(workspace_path).name)
        elif self.cloud_id:
            self.sandbox_service.check_workspace(workspace_path, self.cloud_id)

        with self.snapshot_service.create_snapshot(
            workspace_path
        ) as snapshot_path:

            result: SandboxResult = (
                self.sandbox_service.execute(
                    command=command,
                    workspace_path=str(snapshot_path),
                )
            )

        return TestExecutionResult(
            command=command,
            exit_code=result.exit_code,
            stdout=result.stdout,
            stderr=result.stderr,
            passed=(
                result.exit_code == 0
                and not result.timed_out
            ),
            timed_out=result.timed_out,
        )
