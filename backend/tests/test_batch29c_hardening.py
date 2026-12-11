from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.repository_intelligence import embeddings
from app.services.repository_intelligence.vector_retrieval import (
    _calculate_code_relevance_score,
)


def test_general_repository_symbol_relevance():
    relevant = SimpleNamespace(
        symbol_name="calculate_modulo",
        path="calculator.py",
        content="def calculate_modulo(a, b): return a % b",
    )

    unrelated = SimpleNamespace(
        symbol_name="book_room",
        path="views.py",
        content="booking overlap available room",
    )

    query = "Explain calculate_modulo"

    assert (
        _calculate_code_relevance_score(query, relevant)
        > _calculate_code_relevance_score(query, unrelated)
    )


def test_no_unrelated_hotel_bias():
    chunk = SimpleNamespace(
        symbol_name="room_has_booking_conflict",
        path="views.py",
        content="booking conflict select_for_update",
    )

    assert _calculate_code_relevance_score(
        "calculate modulo", chunk
    ) == 0.0


@pytest.mark.parametrize(
    "invalid",
    [float("nan"), float("inf"), float("-inf")],
)
def test_invalid_embedding_rejected(invalid):
    provider = embeddings.GeminiEmbeddingProvider.__new__(
        embeddings.GeminiEmbeddingProvider
    )

    provider.dimensions = 128

    provider._embed_with_retry = Mock(
        return_value=SimpleNamespace(
            embeddings=[
                SimpleNamespace(
                    values=[invalid] + [0.1] * 127
                )
            ]
        )
    )

    with pytest.raises(
        RuntimeError, match="invalid embedding"
    ):
        provider.embed_text("example")


def test_sdk_timeout_is_retried(monkeypatch):
    provider = embeddings.GeminiEmbeddingProvider.__new__(
        embeddings.GeminiEmbeddingProvider
    )

    provider.model = "test-model"
    provider.dimensions = 128
    provider.rate_limiter = None

    expected = SimpleNamespace(
        embeddings=[
            SimpleNamespace(values=[0.1] * 128)
        ]
    )

    timeout_error = type(
        "APITimeoutError", (Exception,), {}
    )

    call = Mock(side_effect=[
        timeout_error("temporary timeout"),
        expected,
    ])

    provider.client = SimpleNamespace(
        models=SimpleNamespace(
            embed_content=call
        )
    )

    monkeypatch.setattr(
        embeddings.time, "sleep", Mock()
    )

    assert provider.embed_text("example") == [0.1] * 128
    assert call.call_count == 2


def test_unexpected_error_not_retried(monkeypatch):
    provider = embeddings.GeminiEmbeddingProvider.__new__(
        embeddings.GeminiEmbeddingProvider
    )

    provider.model = "test-model"
    provider.dimensions = 128
    provider.rate_limiter = None

    call = Mock(
        side_effect=ValueError("invalid request")
    )

    provider.client = SimpleNamespace(
        models=SimpleNamespace(
            embed_content=call
        )
    )

    monkeypatch.setattr(
        embeddings.time, "sleep", Mock()
    )

    with pytest.raises(ValueError):
        provider.embed_text("example")

    assert call.call_count == 1
