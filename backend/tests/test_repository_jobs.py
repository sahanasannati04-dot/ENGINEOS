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


def test_ingestion_failure_cleans_workspace_and_clears_reference(
    mock_db,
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
            return_value=True,
        ) as mock_delete,
        patch(
            "app.services.queue.repository_jobs.workspace_service.workspace_exists",
            return_value=False,
        ) as mock_exists,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            side_effect=RuntimeError("Embedding failed"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Embedding failed"):
            asyncio.run(
                ingest_repository_job({}, 1)
            )

    mock_delete.assert_called_once_with("test-123")
    mock_exists.assert_called_once_with("test-123")
    assert repository.status == "failed"
    assert repository.workspace_id is None
    mock_db.close.assert_called_once()


def test_missing_workspace_is_treated_as_cleaned(mock_db):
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
            return_value=False,
        ) as mock_delete,
        patch(
            "app.services.queue.repository_jobs.workspace_service.workspace_exists",
            return_value=False,
        ) as mock_exists,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            side_effect=RuntimeError("Indexing failed"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Indexing failed"):
            asyncio.run(
                ingest_repository_job({}, 1)
            )

    mock_delete.assert_called_once_with("test-123")
    mock_exists.assert_called_once_with("test-123")
    assert repository.status == "failed"
    assert repository.workspace_id is None


def test_incomplete_cleanup_preserves_workspace_reference(mock_db):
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
            return_value=False,
        ) as mock_delete,
        patch(
            "app.services.queue.repository_jobs.workspace_service.workspace_exists",
            return_value=True,
        ) as mock_exists,
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            side_effect=RuntimeError("Indexing failed"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Indexing failed"):
            asyncio.run(
                ingest_repository_job({}, 1)
            )

    mock_delete.assert_called_once_with("test-123")
    mock_exists.assert_called_once_with("test-123")
    assert repository.status == "failed"
    assert repository.workspace_id == "test-123"


def test_cleanup_verification_failure_preserves_workspace_reference(
    mock_db,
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
            "app.services.queue.repository_jobs.workspace_service.workspace_exists",
            side_effect=OSError("Verification failed"),
        ),
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            side_effect=RuntimeError("Indexing failed"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Indexing failed"):
            asyncio.run(
                ingest_repository_job({}, 1)
            )

    mock_delete.assert_called_once_with("test-123")
    assert repository.status == "failed"
    assert repository.workspace_id == "test-123"
    mock_db.close.assert_called_once()
