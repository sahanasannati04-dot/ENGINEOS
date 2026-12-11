import asyncio
import threading

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.models.embedding_checkpoint import EmbeddingCheckpoint

from app.services.queue.repository_jobs import (
    ingest_repository_job,
    _run_locked_ingestion,
    _ingest_repository_sync,
)

from app.services.repository_intelligence.embedding_checkpoint import (
    validate_vector,
    generate_checkpointed_embeddings,
)

def test_checkpoint_metadata():
    table = EmbeddingCheckpoint.__table__

    assert table.name == "embedding_checkpoints"

    assert set(table.primary_key.columns.keys()) == {
        "repository_id",
        "namespace",
        "content_hash",
    }

    foreign_key = next(
        iter(table.c.repository_id.foreign_keys)
    )

    assert foreign_key.ondelete == "CASCADE"

def test_valid_checkpoint_vector():
    vector = [0.1] * 128

    assert validate_vector(vector, 128) == vector

@pytest.mark.parametrize(
    "invalid",
    [
        [0.1] * 64,
        [float("nan")] * 128,
        [float("inf")] * 128,
        [True] * 128,
        ["invalid"] * 128,
    ],
)
def test_invalid_checkpoint_vector(invalid):
    with pytest.raises(ValueError):
        validate_vector(invalid, 128)

def test_busy_repository_is_not_indexed():
    engine = MagicMock()

    connection = (
        engine.connect.return_value.__enter__.return_value
    )

    connection.execute.return_value.scalar_one.return_value = False

    with (
        patch(
            "app.services.queue.repository_jobs.engine",
            engine,
        ),
        patch(
            "app.services.queue.repository_jobs._ingest_repository_sync"
        ) as ingestion,
    ):
        result = _run_locked_ingestion({}, 1)

    assert result["status"] == "busy"
    assert result["skipped"] is True

    ingestion.assert_not_called()

def test_interrupted_repository_recovers():
    repository = SimpleNamespace(
        id=1,
        status="analyzing",
        workspace_id=None,
        url="https://github.com/example/repo",
        default_branch="main",
    )

    db = MagicMock()
    db.get.return_value = repository

    with (
        patch(
            "app.services.queue.repository_jobs.SessionLocal",
            return_value=db,
        ),
        patch(
            "app.services.queue.repository_jobs.workspace_service.clone_repository",
            return_value=("a" * 32, MagicMock()),
        ),
        patch(
            "app.services.queue.repository_jobs.ingest_repository_chunks",
            return_value={"chunks_created": 3},
        ),
    ):
        result = _ingest_repository_sync(
            {"recovery_lock_acquired": True},
            1,
        )

    assert result["status"] == "ready"
    assert result["chunks_created"] == 3

def test_checkpoint_reused_without_api_call():
    import json

    provider = MagicMock()
    provider.model = "test-model"
    provider.dimensions = 128

    engine = MagicMock()

    connection = (
        engine.connect.return_value.__enter__.return_value
    )

    connection.execute.return_value.scalar_one_or_none.return_value = (
        json.dumps([0.1] * 128)
    )

    with patch(
        "app.services.repository_intelligence.embedding_checkpoint.engine",
        engine,
    ):
        vectors = generate_checkpointed_embeddings(
            repository_id=1,
            provider=provider,
            texts=["example", "example"],
        )

    assert len(vectors) == 2
    assert vectors[0] == vectors[1]

    provider.embed_text.assert_not_called()

def test_checkpoint_saved_after_generation():
    provider = MagicMock()
    provider.model = "test-model"
    provider.dimensions = 128
    provider.embed_text.return_value = [0.1] * 128

    engine = MagicMock()

    reader = (
        engine.connect.return_value.__enter__.return_value
    )

    reader.execute.return_value.scalar_one_or_none.return_value = None

    writer = (
        engine.begin.return_value.__enter__.return_value
    )

    with patch(
        "app.services.repository_intelligence.embedding_checkpoint.engine",
        engine,
    ):
        vectors = generate_checkpointed_embeddings(
            repository_id=1,
            provider=provider,
            texts=["example", "example"],
        )

    assert len(vectors) == 2

    provider.embed_text.assert_called_once_with("example")
    writer.execute.assert_called_once()

def test_cancellation_waits_for_ingestion_thread():
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def fake_ingestion(ctx, repository_id):
        started.set()

        try:
            if not release.wait(timeout=5):
                raise RuntimeError("Test timed out")
            return {"status": "ready"}
        finally:
            finished.set()

    async def scenario():
        with patch(
            "app.services.queue.repository_jobs._run_locked_ingestion",
            side_effect=fake_ingestion,
        ):
            task = asyncio.create_task(
                ingest_repository_job({}, 1)
            )

            try:
                assert await asyncio.to_thread(
                    started.wait, 2
                )

                task.cancel()

                await asyncio.sleep(0.05)

                assert not task.done()

                release.set()

                with pytest.raises(asyncio.CancelledError):
                    await asyncio.wait_for(task, timeout=3)

                assert finished.is_set()

            finally:
                release.set()

    asyncio.run(scenario())
