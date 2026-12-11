import re
from pathlib import Path, PureWindowsPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.repository import Repository
from app.services.execution_service import RepositoryTestExecutionService
from app.services.repository.workspace_service import RepositoryWorkspaceService


class ExecutionToolError(Exception):
    """Raised when test execution input is invalid or unsafe."""


def _validate_workspace_id(workspace_id: str | None) -> str:
    if not isinstance(workspace_id, str) or not re.fullmatch(r"[0-9a-f]{32}", workspace_id):
        raise ExecutionToolError("Repository workspace ID is invalid.")
    return workspace_id


def _validate_test_target(test_target: str | None, workspace_path: Path) -> str | None:
    if test_target is None:
        return None
    if not isinstance(test_target, str):
        raise ExecutionToolError("test_target must be a string.")

    test_target = test_target.strip()
    if not test_target:
        return None
    if "\x00" in test_target:
        raise ExecutionToolError("test_target contains an invalid character.")

    normalized = test_target.replace("\\", "/")
    target_path = normalized.split("::", 1)[0]

    if (
        not target_path
        or normalized.startswith("-")
        or Path(target_path).is_absolute()
        or PureWindowsPath(target_path).is_absolute()
    ):
        raise ExecutionToolError("test_target must be a safe repository-relative path.")

    if ".." in target_path.split("/"):
        raise ExecutionToolError("test_target must stay inside the repository workspace.")

    resolved_workspace = workspace_path.resolve()
    resolved_target = (resolved_workspace / target_path).resolve()

    try:
        resolved_target.relative_to(resolved_workspace)
    except ValueError as exc:
        raise ExecutionToolError(
            "test_target must stay inside the repository workspace."
        ) from exc

    if not resolved_target.exists():
        raise ExecutionToolError(
            "test_target does not exist inside the repository workspace."
        )
    if not (resolved_target.is_file() or resolved_target.is_dir()):
        raise ExecutionToolError("test_target must identify a file or directory.")

    return normalized


def prepare_test_execution(
    db: Session,
    repository_id: int,
    test_target: str | None = None,
) -> dict:
    """Execute tests only in the workspace belonging to the selected repository."""
    repository = db.scalar(
        select(Repository).where(Repository.id == repository_id)
    )
    if repository is None:
        raise ExecutionToolError("Repository does not exist.")

    workspace_id = _validate_workspace_id(repository.workspace_id)
    workspace_service = RepositoryWorkspaceService()
    workspace_path = workspace_service.get_workspace_path(workspace_id).resolve()

    if not workspace_path.exists() or not workspace_path.is_dir():
        raise ExecutionToolError("Repository workspace does not exist.")

    validated_target = _validate_test_target(test_target, workspace_path)

    result = RepositoryTestExecutionService().execute_tests(
        workspace_path=str(workspace_path),
        test_target=validated_target,
    )

    return {
        "command": result.command,
        "exit_code": result.exit_code,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "passed": result.passed,
        "timed_out": result.timed_out,
    }
