from unittest.mock import MagicMock

import pytest

from app.services.repository_intelligence.file_reindex import (
    refresh_file_index,
)


def make_provider():
    provider = MagicMock()
    provider.embed_texts.side_effect = (
        lambda texts: [[0.1] * 128 for _ in texts]
    )
    return provider


def test_refresh_modified_file(tmp_path):
    target = tmp_path / "calculator.py"
    target.write_text(
        "def add(a, b):\n    return a + b\n",
        encoding="utf-8",
    )

    db = MagicMock()
    provider = make_provider()

    result = refresh_file_index(
        db, 1, str(tmp_path), "calculator.py",
        embedding_provider=provider,
    )

    assert result == 1
    records = db.add_all.call_args.args[0]
    assert records[0].repository_id == 1
    assert records[0].symbol_name == "add"
    assert "return a + b" in records[0].content
    db.execute.assert_called_once()
    db.commit.assert_not_called()


def test_deleted_file_removes_chunks(tmp_path):
    db = MagicMock()
    provider = make_provider()

    result = refresh_file_index(
        db, 1, str(tmp_path), "removed.py",
        deleted=True,
        embedding_provider=provider,
    )

    assert result == 0
    db.execute.assert_called_once()
    db.add_all.assert_not_called()
    provider.embed_texts.assert_not_called()
    db.commit.assert_not_called()


def test_embedding_failure_preserves_index(tmp_path):
    target = tmp_path / "app.py"
    target.write_text(
        "def hello():\n    return 1\n",
        encoding="utf-8",
    )

    db = MagicMock()
    provider = make_provider()
    provider.embed_texts.side_effect = RuntimeError(
        "Provider unavailable"
    )

    with pytest.raises(RuntimeError):
        refresh_file_index(
            db, 1, str(tmp_path), "app.py",
            embedding_provider=provider,
        )

    db.execute.assert_not_called()
    db.add_all.assert_not_called()
    db.commit.assert_not_called()


def test_invalid_embedding_preserves_index(tmp_path):
    target = tmp_path / "app.py"
    target.write_text(
        "def hello():\n    return 1\n",
        encoding="utf-8",
    )

    db = MagicMock()
    provider = make_provider()
    provider.embed_texts.side_effect = None
    provider.embed_texts.return_value = [[0.1] * 64]

    with pytest.raises(ValueError):
        refresh_file_index(
            db, 1, str(tmp_path), "app.py",
            embedding_provider=provider,
        )

    db.execute.assert_not_called()


def test_non_python_file_does_not_reindex(tmp_path):
    db = MagicMock()

    result = refresh_file_index(
        db, 1, str(tmp_path), "README.md",
    )

    assert result == 0
    db.execute.assert_not_called()


def test_path_traversal_rejected(tmp_path):
    db = MagicMock()

    with pytest.raises(ValueError):
        refresh_file_index(
            db, 1, str(tmp_path), "../outside.py",
        )

    db.execute.assert_not_called()


def test_rollback_refreshes_original_content(tmp_path):
    target = tmp_path / "calculator.py"
    target.write_text(
        "def add(a, b):\n    return a + b\n",
        encoding="utf-8",
    )

    db = MagicMock()
    provider = make_provider()

    refresh_file_index(
        db, 1, str(tmp_path), "calculator.py",
        embedding_provider=provider,
    )

    target.write_text(
        "def add(a, b):\n    return a - b\n",
        encoding="utf-8",
    )

    refresh_file_index(
        db, 1, str(tmp_path), "calculator.py",
        embedding_provider=provider,
    )

    target.write_text(
        "def add(a, b):\n    return a + b\n",
        encoding="utf-8",
    )

    refresh_file_index(
        db, 1, str(tmp_path), "calculator.py",
        embedding_provider=provider,
    )

    records = db.add_all.call_args.args[0]
    assert "return a + b" in records[0].content
    assert db.execute.call_count == 3
    db.commit.assert_not_called()


def test_file_without_functions_removes_old_chunks(tmp_path):
    target = tmp_path / "app.py"
    target.write_text("value = 1\n", encoding="utf-8")

    db = MagicMock()
    provider = make_provider()

    result = refresh_file_index(
        db, 1, str(tmp_path), "app.py",
        embedding_provider=provider,
    )

    assert result == 0
    db.execute.assert_called_once()
    db.add_all.assert_not_called()
    provider.embed_texts.assert_not_called()


def test_missing_modified_file_rejected(tmp_path):
    db = MagicMock()

    with pytest.raises(FileNotFoundError):
        refresh_file_index(
            db, 1, str(tmp_path), "missing.py",
        )

    db.execute.assert_not_called()


def test_default_provider_avoids_checkpoint_transaction(
    tmp_path, monkeypatch
):
    from app.services.repository_intelligence import file_reindex
    from app.services.repository_intelligence import embedding_checkpoint

    target = tmp_path / "calculator.py"
    target.write_text(
        "def square(n):\n    return n * n\n",
        encoding="utf-8",
    )

    db = MagicMock()
    provider = make_provider()
    factory = MagicMock(return_value=provider)

    forbidden_checkpoint = MagicMock(
        side_effect=AssertionError(
            "Independent checkpoint transaction is forbidden"
        )
    )

    monkeypatch.setattr(
        file_reindex,
        "GeminiEmbeddingProvider",
        factory,
    )

    monkeypatch.setattr(
        embedding_checkpoint,
        "generate_checkpointed_embeddings",
        forbidden_checkpoint,
    )

    monkeypatch.setattr(
        file_reindex,
        "generate_checkpointed_embeddings",
        forbidden_checkpoint,
        raising=False,
    )

    result = refresh_file_index(
        db,
        1,
        str(tmp_path),
        "calculator.py",
    )

    assert result == 1

    factory.assert_called_once_with(
        model="gemini-embedding-2",
        dimensions=128,
    )

    provider.embed_texts.assert_called_once()
    forbidden_checkpoint.assert_not_called()

    records = db.add_all.call_args.args[0]
    assert records[0].symbol_name == "square"

    db.commit.assert_not_called()
