
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services.repository_intelligence.chunk_ingestion import (
    ingest_repository_chunks,
)

def make_chunk(chunk_id="chunk-1"):
    return SimpleNamespace(
        chunk_id=chunk_id,
        content="print('Hello World')",
        path="main.py",
        chunk_type="function",
        symbol_name="hello",
        start_line=1,
        end_line=2,
    )

def make_embedding():
    return [0.1] * 128

def make_provider(embeddings):
    provider = MagicMock()
    provider.embed_texts.return_value = embeddings
    return provider

def test_successful_ingestion_creates_chunks():
    db = MagicMock()
    chunks = [make_chunk(), make_chunk("chunk-2")]
    embeddings = [make_embedding(), make_embedding()]
    provider = make_provider(embeddings)

    with patch(
        "app.services.repository_intelligence.chunk_ingestion.chunk_repository",
        return_value=chunks,
    ):
        result = ingest_repository_chunks(
            db=db,
            repository_id=1,
            repository_path="workspace/test",
            embedding_provider=provider,
        )

    assert result == {
        "repository_id": 1,
        "chunks_created": 2,
    }
    db.execute.assert_called_once()
    db.add_all.assert_called_once()
    assert len(db.add_all.call_args.args[0]) == 2
    db.commit.assert_called_once()

def test_embedding_count_mismatch_preserves_existing_chunks():
    db = MagicMock()
    chunks = [make_chunk(), make_chunk("chunk-2")]
    provider = make_provider([make_embedding()])

    with patch(
        "app.services.repository_intelligence.chunk_ingestion.chunk_repository",
        return_value=chunks,
    ):
        with pytest.raises(
            ValueError,
            match="Embedding count does not match chunk count",
        ):
            ingest_repository_chunks(
                db=db,
                repository_id=1,
                repository_path="workspace/test",
                embedding_provider=provider,
            )

    db.execute.assert_not_called()
    db.add_all.assert_not_called()
    db.commit.assert_not_called()

def test_invalid_embedding_dimensions_preserve_existing_chunks():
    db = MagicMock()
    chunks = [make_chunk()]
    provider = make_provider([[0.1] * 64])

    with patch(
        "app.services.repository_intelligence.chunk_ingestion.chunk_repository",
        return_value=chunks,
    ):
        with pytest.raises(
            ValueError,
            match="expected 128",
        ):
            ingest_repository_chunks(
                db=db,
                repository_id=1,
                repository_path="workspace/test",
                embedding_provider=provider,
            )

    db.execute.assert_not_called()
    db.commit.assert_not_called()

@pytest.mark.parametrize(
    "invalid_value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        "invalid",
    ],
)
def test_invalid_embedding_values_are_rejected(invalid_value):
    db = MagicMock()
    embedding = make_embedding()
    embedding[0] = invalid_value
    provider = make_provider([embedding])

    with patch(
        "app.services.repository_intelligence.chunk_ingestion.chunk_repository",
        return_value=[make_chunk()],
    ):
        with pytest.raises(
            ValueError,
            match="invalid numeric value",
        ):
            ingest_repository_chunks(
                db=db,
                repository_id=1,
                repository_path="workspace/test",
                embedding_provider=provider,
            )

    db.execute.assert_not_called()
    db.commit.assert_not_called()

def test_empty_repository_preserves_old_chunks():
    db = MagicMock()
    provider = make_provider([])

    with patch(
        "app.services.repository_intelligence.chunk_ingestion.chunk_repository",
        return_value=[],
    ):
        with pytest.raises(
            ValueError,
            match="no indexable code chunks",
        ):
            ingest_repository_chunks(
                db=db,
                repository_id=1,
                repository_path="workspace/test",
                embedding_provider=provider,
            )

    provider.embed_texts.assert_not_called()
    db.execute.assert_not_called()
    db.add_all.assert_not_called()
    db.commit.assert_not_called()


def test_database_failure_rolls_back():
    db = MagicMock()
    db.commit.side_effect = RuntimeError("Database failure")
    provider = make_provider([make_embedding()])

    with patch(
        "app.services.repository_intelligence.chunk_ingestion.chunk_repository",
        return_value=[make_chunk()],
    ):
        with pytest.raises(
            RuntimeError,
            match="Database failure",
        ):
            ingest_repository_chunks(
                db=db,
                repository_id=1,
                repository_path="workspace/test",
                embedding_provider=provider,
            )

    db.rollback.assert_called_once()