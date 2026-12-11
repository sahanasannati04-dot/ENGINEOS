
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app.schemas.repository import RepositoryCreate

from app.services.repository.url_security import (
    validate_repository_url,
)

from app.services.repository.git_service import (
    GitRepositoryService,
    GitRepositoryError,
)

@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/psf/requests",
        "https://github.com/example/project.git",
        "https://gitlab.com/group/subgroup/project",
        "https://bitbucket.org/team/project",
    ],
)
def test_supported_repository_urls(url):
    assert validate_repository_url(url) == url

    repository = RepositoryCreate(
        name="Test Repository",
        url=url,
    )

    assert str(repository.url) == url

@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/example/project",
        "https://localhost/example/project",
        "https://127.0.0.1/example/project",
        "https://169.254.169.254/example/project",
        "https://10.0.0.1/example/project",
        "https://[::1]/example/project",
        "https://github.com.evil.example/user/repo",
        "https://evil.example/user/repo",
        "https://github.com:8443/user/repo",
        "https://user:password@github.com/user/repo",
        "https://github.com/user/repo?token=secret",
        "https://github.com/user/repo#fragment",
        "file:///etc/passwd",
        "ssh://github.com/user/repo",
        "https://github.com/",
    ],
)
def test_unsafe_repository_urls_are_rejected(url):
    with pytest.raises(ValueError):
        validate_repository_url(url)

    with pytest.raises(ValidationError):
        RepositoryCreate(
            name="Unsafe Repository",
            url=url,
        )

@pytest.mark.parametrize(
    "workspace_id",
    [
        "../outside",
        "../../outside",
        "/tmp/outside",
        "C:/Windows",
        "invalid",
        "",
    ],
)
def test_invalid_workspace_identifiers(
    tmp_path,
    workspace_id,
):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    with pytest.raises(GitRepositoryError):
        service.get_repository_path(workspace_id)

def test_valid_workspace_identifier(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    workspace_id = "a" * 32

    assert service.get_repository_path(
        workspace_id
    ) == tmp_path / workspace_id

def test_unsafe_url_never_reaches_git(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    with patch(
        "app.services.repository.git_service.subprocess.run"
    ) as run:
        with pytest.raises(GitRepositoryError):
            service.clone_repository(
                "https://localhost/private/repository"
            )

        run.assert_not_called()

def test_git_option_like_branch_is_rejected(tmp_path):
    service = GitRepositoryService(
        workspace_root=str(tmp_path)
    )

    with patch(
        "app.services.repository.git_service.subprocess.run"
    ) as run:
        with pytest.raises(GitRepositoryError):
            service.clone_repository(
                "https://github.com/example/project",
                branch="--help",
            )

        run.assert_not_called()