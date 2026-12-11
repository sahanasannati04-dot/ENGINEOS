
from pathlib import Path
from unittest.mock import patch

import pytest

from app.models.code_modification import CodeModification
from app.models.project import Project
from app.models.repository import Repository
from app.models.user import User
from app.services.tools.code_modification_tool import (
    prepare_code_modification,
)


def _create_repository(
    db_session,
    workspace_id: str,
) -> Repository:
    user = User(
        email="modification-persistence@test.local",
        full_name="Modification Persistence Test User",
        hashed_password="test-password-hash",
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(
        name="Modification Persistence Test Project",
        description="Test project for code modification persistence.",
        owner_id=user.id,
    )

    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    repository = Repository(
        name="Modification Persistence Test Repository",
        url="https://github.com/example/test-repository.git",
        default_branch="main",
        language="Python",
        status="ready",
        workspace_id=workspace_id,
        project_id=project.id,
    )

    db_session.add(repository)
    db_session.commit()
    db_session.refresh(repository)

    return repository


def test_prepare_persists_modification(
    db_session,
    tmp_path: Path,
):
    target_file = tmp_path / "app.py"

    original_content = (
        "def hello():\n"
        "    return 'hello'\n"
    )

    proposed_content = (
        "def hello():\n"
        "    return 'hello world'\n"
    )

    target_file.write_text(
        original_content,
        encoding="utf-8",
    )

    repository = _create_repository(
        db_session=db_session,
        workspace_id=tmp_path.name,
    )

    with patch(
        "app.services.tools.code_modification_tool."
        "_get_repository_workspace_path",
        return_value=str(tmp_path),
    ):
        result = prepare_code_modification(
            db=db_session,
            repository_id=repository.id,
            modification_request="Change hello response.",
            file_path="app.py",
            proposed_content=proposed_content,
        )

    assert result["operation"] == "prepare"
    assert result["status"] == "prepared"
    assert result["approval_required"] is True
    assert result["modification_id"] is not None

    modification = db_session.get(
        CodeModification,
        result["modification_id"],
    )

    assert modification is not None
    assert modification.repository_id == repository.id
    assert modification.file_path == "app.py"
    assert modification.status == "prepared"
    assert modification.original_content == original_content
    assert modification.proposed_content == proposed_content
    assert modification.applied_content is None
    assert modification.approval_required is True

    assert target_file.read_text(
        encoding="utf-8",
    ) == original_content


@pytest.mark.parametrize(
    "operation",
    ["apply", "rollback"],
)
def test_agent_cannot_apply_or_rollback_modifications(
    db_session,
    tmp_path: Path,
    operation: str,
):
    target_file = tmp_path / "app.py"

    original_content = "old\n"
    proposed_content = "new\n"

    target_file.write_text(
        original_content,
        encoding="utf-8",
    )

    repository = _create_repository(
        db_session=db_session,
        workspace_id=tmp_path.name,
    )

    with patch(
        "app.services.tools.code_modification_tool."
        "_get_repository_workspace_path",
        return_value=str(tmp_path),
    ):
        prepared = prepare_code_modification(
            db=db_session,
            repository_id=repository.id,
            modification_request="Prepare app.py change.",
            file_path="app.py",
            proposed_content=proposed_content,
        )

        with pytest.raises(
            ValueError,
            match="Applying and rolling back require an authenticated user action",
        ):
            prepare_code_modification(
                db=db_session,
                repository_id=repository.id,
                modification_request=f"Attempt to {operation} app.py.",
                operation=operation,
                file_path="app.py",
                original_content=original_content,
                proposed_content=proposed_content,
                applied_content=proposed_content,
                modification_id=prepared["modification_id"],
            )

    persisted = db_session.get(
        CodeModification,
        prepared["modification_id"],
    )

    assert persisted is not None
    assert persisted.status == "prepared"
    assert persisted.applied_content is None

    assert target_file.read_text(
        encoding="utf-8",
    ) == original_content
