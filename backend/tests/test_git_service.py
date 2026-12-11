from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.services.repository.git_service import (
    GitRepositoryError,
    GitRepositoryService,
)


def test_clone_timeout_removes_partial_workspace(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    workspace_path = tmp_path / "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    workspace_path.mkdir()
    (workspace_path / "partial_file.txt").write_text(
        "partial clone"
    )

    timeout_error = TimeoutError("clone timed out")

    with patch(
        "app.services.repository.git_service.uuid.uuid4",
        return_value=SimpleNamespace(
            hex="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        ),
    ), patch(
        "app.services.repository.git_service.subprocess.run",
        side_effect=__import__(
            "subprocess"
        ).TimeoutExpired(
            cmd=["git", "clone"],
            timeout=300,
        ),
    ):
        with pytest.raises(
            GitRepositoryError,
            match="Git clone operation timed out.",
        ):
            service.clone_repository(
                repository_url="https://github.com/example/repo.git"
            )

    assert not workspace_path.exists()


def test_clone_failure_removes_partial_workspace(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    workspace_path = tmp_path / "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    workspace_path.mkdir()
    (workspace_path / "partial_file.txt").write_text(
        "partial clone"
    )

    process_result = SimpleNamespace(
        returncode=128,
        stderr="fatal: repository not found",
        stdout="",
    )

    with patch(
        "app.services.repository.git_service.uuid.uuid4",
        return_value=SimpleNamespace(
            hex="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        ),
    ), patch(
        "app.services.repository.git_service.subprocess.run",
        return_value=process_result,
    ):
        with pytest.raises(
            GitRepositoryError,
            match="Git clone failed. Verify the repository URL, branch and network connectivity.",
        ):
            service.clone_repository(
                repository_url="https://github.com/example/repo.git"
            )

    assert not workspace_path.exists()


def test_successful_clone_returns_workspace_information(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    process_result = SimpleNamespace(
        returncode=0,
        stderr="",
        stdout="",
    )

    with patch(
        "app.services.repository.git_service.uuid.uuid4",
        return_value=SimpleNamespace(
            hex="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        ),
    ), patch(
        "app.services.repository.git_service.subprocess.run",
        return_value=process_result,
    ) as mock_run, patch.object(
        service,
        "verify_repository",
        return_value=True,
    ) as mock_verify:
        workspace_id, repository_path = (
            service.clone_repository(
                repository_url="https://github.com/example/repo.git",
                branch="main",
            )
        )

    assert workspace_id == "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    assert repository_path == (
        Path(tmp_path) / "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    )

    mock_run.assert_called_once()
    mock_verify.assert_called_once_with(repository_path)

def test_clone_rejects_invalid_git_boundary(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    process_result = SimpleNamespace(
        returncode=0,
        stderr="",
        stdout="",
    )

    with patch(
        "app.services.repository.git_service.subprocess.run",
        return_value=process_result,
    ), patch.object(
        service,
        "verify_repository",
        return_value=False,
    ):
        with pytest.raises(
            GitRepositoryError,
            match="boundary validation",
        ):
            service.clone_repository(
                repository_url="https://github.com/example/repo.git"
            )


def test_verify_repository_rejects_parent_boundary(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    workspace = tmp_path / "child"
    workspace.mkdir()
    (workspace / ".git").mkdir()

    with patch(
        "app.services.repository.git_service.subprocess.check_output",
        return_value=str(tmp_path.resolve()),
    ):
        assert service.verify_repository(workspace) is False


def test_verify_repository_rejects_empty_metadata(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    workspace = tmp_path / "child"
    workspace.mkdir()
    (workspace / ".git").mkdir()

    with patch(
        "app.services.repository.git_service.subprocess.check_output",
        side_effect=__import__("subprocess").CalledProcessError(
            128, ["git", "rev-parse"]
        ),
    ):
        assert service.verify_repository(workspace) is False


def test_verify_repository_accepts_valid_boundary(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    workspace = tmp_path / "child"
    workspace.mkdir()
    (workspace / ".git").mkdir()

    with patch(
        "app.services.repository.git_service.subprocess.check_output",
        side_effect=[
            str(workspace.resolve()),
            str((workspace / ".git").resolve()),
            "valid-head",
            "main.py",
        ],
    ):
        assert service.verify_repository(workspace) is True
