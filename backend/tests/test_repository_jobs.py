import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services.queue.repository_jobs import (
    ingest_repository_job,
)


@pytest.fixture
def repository():
    return SimpleNamespace(
        id=1,
        url="https://github.com/example/test-repo",
        default_branch="main",
        workspace_id=None,
        status="pending",
    )


@pytest.fixture
def mock_db(repository):
    db = MagicMock()
    db.get.return_value = repository
    return db


def test_successful_repository_ingestion(mock_db):
    workspace_path = MagicMock()
    workspace_path.__str__.return_value = "workspace/test-123"

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository",
            return_value=("test-123", workspace_path),
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.delete_workspace",
        ) as mock_delete,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            return_value={"chunks_created": 5},
        ) as mock_ingestion,
    ):
        result = asyncio.run(
            ingest_repository_job({}, 1)
        )

    assert result == {
        "repository_id": 1,
        "workspace_id": "test-123",
        "status": "ready",
        "chunks_created": 5,
    }
    assert mock_db.commit.call_count == 4
    mock_ingestion.assert_called_once()
    mock_delete.assert_not_called()
    mock_db.close.assert_called_once()


def test_missing_repository_raises_error():
    db = MagicMock()
    db.get.return_value = None

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=db,
        ),
        pytest.raises(ValueError, match="Repository 999 not found"),
    ):
        asyncio.run(
            ingest_repository_job({}, 999)
        )

    db.close.assert_called_once()


def test_clone_failure_marks_repository_failed(mock_db):
    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository",
            side_effect=RuntimeError("Clone failed"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Clone failed"):
            asyncio.run(
                ingest_repository_job({}, 1)
            )

    assert mock_db.get.return_value.status == "failed"
    assert mock_db.rollback.called
    mock_db.close.assert_called_once()



@pytest.mark.parametrize(
    "message",
    [
        "Embedding failed",
        "Indexing failed",
        "Quota exceeded",
        "Network unavailable",
    ],
)
def test_ingestion_failure_preserves_workspace(
    mock_db,
    message,
):
    repository = mock_db.get.return_value

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository",
            return_value=("test-123", MagicMock()),
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.delete_workspace",
        ) as mock_delete,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            side_effect=RuntimeError(message),
        ),
    ):
        with pytest.raises(RuntimeError, match=message):
            asyncio.run(ingest_repository_job({}, 1))

    mock_delete.assert_not_called()
    assert repository.status == "failed"
    assert repository.workspace_id == "test-123"
    mock_db.rollback.assert_called()
    mock_db.close.assert_called_once()


def test_duplicate_ready_job_does_not_change_repository(mock_db):
    repository = mock_db.get.return_value
    repository.status = "ready"
    repository.workspace_id = "existing"

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository"
        ) as clone,
    ):
        result = asyncio.run(
            ingest_repository_job({}, 1)
        )

    assert result["skipped"] is True
    assert repository.status == "ready"
    assert repository.workspace_id == "existing"

    clone.assert_not_called()
    mock_db.commit.assert_not_called()

def test_failed_workspace_reused(mock_db, tmp_path):
    repository = mock_db.get.return_value
    repository.status = "failed"
    repository.workspace_id = "a" * 32

    (tmp_path / ".git").mkdir()

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.get_workspace_path",
            return_value=tmp_path,
        ),
        patch(
            "app.services.queue.repository_jobs.subprocess.check_output",
            side_effect=[
                str(tmp_path.resolve()),
                str((tmp_path / ".git").resolve()),
                "valid-head",
                repository.url,
                "main",
                "",
                "example.py",
            ],
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository"
        ) as clone,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            return_value={"chunks_created": 5},
        ),
    ):
        result = asyncio.run(
            ingest_repository_job({}, 1)
        )

    assert result["status"] == "ready"
    assert result["workspace_id"] == "a" * 32
    clone.assert_not_called()

def test_failed_workspace_mismatch_preserved(mock_db, tmp_path):
    repository = mock_db.get.return_value
    repository.status = "failed"
    repository.workspace_id = "a" * 32

    (tmp_path / ".git").mkdir()

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.get_workspace_path",
            return_value=tmp_path,
        ),
        patch(
            "app.services.queue.repository_jobs.subprocess.check_output",
            side_effect=[
                str(tmp_path.resolve()),
                str((tmp_path / ".git").resolve()),
                "valid-head",
                "wrong-origin",
            ],
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.delete_workspace"
        ) as delete,
    ):
        with pytest.raises(ValueError, match="origin mismatch"):
            asyncio.run(
                ingest_repository_job({}, 1)
            )

    assert repository.status == "failed"
    assert repository.workspace_id == "a" * 32
    delete.assert_not_called()


def test_parent_git_repository_is_rejected(mock_db, tmp_path):
    repository = mock_db.get.return_value
    repository.status = "failed"
    repository.workspace_id = "a" * 32

    (tmp_path / ".git").mkdir()

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.get_workspace_path",
            return_value=tmp_path,
        ),
        patch(
            "app.services.queue.repository_jobs.subprocess.check_output",
            return_value=str(tmp_path.parent.resolve()),
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.delete_workspace",
        ) as delete,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
        ) as ingest,
    ):
        with pytest.raises(ValueError, match="boundary mismatch"):
            asyncio.run(ingest_repository_job({}, 1))

    delete.assert_not_called()
    ingest.assert_not_called()
    assert repository.status == "failed"
    assert repository.workspace_id == "a" * 32


def test_empty_index_cannot_be_ready(mock_db):
    repository = mock_db.get.return_value

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=mock_db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository",
            return_value=("test-123", MagicMock()),
        ),
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            return_value={"chunks_created": 0},
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.delete_workspace",
        ) as delete,
    ):
        with pytest.raises(ValueError, match="No indexable"):
            asyncio.run(ingest_repository_job({}, 1))

    assert repository.status == "failed"
    assert repository.workspace_id == "test-123"
    delete.assert_not_called()
