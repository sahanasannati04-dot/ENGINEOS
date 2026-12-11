import math
from unittest.mock import MagicMock, patch

import pytest

from app.services.repository_intelligence.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
    LocalEmbeddingProvider,
)


# --------------------------------------------------
# EmbeddingProvider tests
# --------------------------------------------------


def test_embedding_provider_embed_texts():
    class FakeEmbeddingProvider(EmbeddingProvider):
        def embed_text(self, text: str) -> list[float]:
            return [float(len(text)), 1.0]

    provider = FakeEmbeddingProvider()

    results = provider.embed_texts(
        ["hello", "world!"]
    )

    assert results == [
        [5.0, 1.0],
        [6.0, 1.0],
    ]


# --------------------------------------------------
# LocalEmbeddingProvider tests
# --------------------------------------------------


def test_local_embedding_returns_configured_dimensions():
    provider = LocalEmbeddingProvider(dimensions=64)

    result = provider.embed_text("hello world")

    assert len(result) == 64


def test_local_embedding_is_normalized():
    provider = LocalEmbeddingProvider(dimensions=128)

    result = provider.embed_text("repository intelligence")

    magnitude = math.sqrt(
        sum(value * value for value in result)
    )

    assert magnitude == pytest.approx(1.0)


def test_local_embedding_is_deterministic():
    provider = LocalEmbeddingProvider(dimensions=32)

    first = provider.embed_text("same input")
    second = provider.embed_text("same input")

    assert first == second


def test_local_embedding_changes_for_different_inputs():
    provider = LocalEmbeddingProvider(dimensions=32)

    first = provider.embed_text("first input")
    second = provider.embed_text("second input")

    assert first != second


def test_local_embedding_handles_zero_dimensions():
    provider = LocalEmbeddingProvider(dimensions=0)

    result = provider.embed_text("hello")

    assert result == []


# --------------------------------------------------
# GeminiEmbeddingProvider tests
# --------------------------------------------------


def test_gemini_provider_rejects_missing_api_key():
    settings = MagicMock()
    settings.gemini_api_key = None
    settings.gemini_timeout_ms = 20000

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ):
        with pytest.raises(
            ValueError,
            match="GEMINI_API_KEY is not configured",
        ):
            GeminiEmbeddingProvider()


def test_gemini_provider_initializes_client():
    settings = MagicMock()
    settings.gemini_api_key = "test-api-key"
    settings.gemini_timeout_ms = 20000

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ), patch(
        "app.services.repository_intelligence.embeddings.genai.Client"
    ) as mock_client:

        provider = GeminiEmbeddingProvider(
            model="test-model",
            dimensions=64,
        )

    mock_client.assert_called_once()

    kwargs = mock_client.call_args.kwargs

    assert kwargs["api_key"] == "test-api-key"
    assert kwargs["http_options"].timeout == 20000
    assert kwargs["http_options"].retry_options.attempts == 1

    assert provider.model == "test-model"
    assert provider.dimensions == 64


def test_gemini_provider_handles_empty_input():
    settings = MagicMock()
    settings.gemini_api_key = "test-api-key"
    settings.gemini_timeout_ms = 20000

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ), patch(
        "app.services.repository_intelligence.embeddings.genai.Client"
    ):
        provider = GeminiEmbeddingProvider(dimensions=32)

    result = provider.embed_text("   ")

    assert result == [0.0] * 32


def test_gemini_provider_returns_embedding():
    settings = MagicMock()
    settings.gemini_api_key = "test-api-key"
    settings.gemini_timeout_ms = 20000

    expected_embedding = [0.1] * 32

    mock_client = MagicMock()
    mock_client.models.embed_content.return_value.embeddings = [
        MagicMock(values=expected_embedding)
    ]

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ), patch(
        "app.services.repository_intelligence.embeddings.genai.Client",
        return_value=mock_client,
    ):
        provider = GeminiEmbeddingProvider(dimensions=32)

    result = provider.embed_text("hello world")

    assert result == expected_embedding
    mock_client.models.embed_content.assert_called_once()


def test_gemini_provider_rejects_missing_embeddings():
    settings = MagicMock()
    settings.gemini_api_key = "test-api-key"
    settings.gemini_timeout_ms = 20000

    mock_client = MagicMock()
    mock_client.models.embed_content.return_value.embeddings = []

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ), patch(
        "app.services.repository_intelligence.embeddings.genai.Client",
        return_value=mock_client,
    ):
        provider = GeminiEmbeddingProvider(dimensions=32)

    with pytest.raises(
        RuntimeError,
        match="Gemini returned no embedding",
    ):
        provider.embed_text("hello")


def test_gemini_provider_rejects_none_embedding_values():
    settings = MagicMock()
    settings.gemini_api_key = "test-api-key"
    settings.gemini_timeout_ms = 20000

    mock_client = MagicMock()
    mock_client.models.embed_content.return_value.embeddings = [
        MagicMock(values=None)
    ]

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ), patch(
        "app.services.repository_intelligence.embeddings.genai.Client",
        return_value=mock_client,
    ):
        provider = GeminiEmbeddingProvider(dimensions=32)

    with pytest.raises(
        RuntimeError,
        match="Gemini returned an empty embedding",
    ):
        provider.embed_text("hello")


def test_gemini_provider_rejects_unexpected_dimensions():
    settings = MagicMock()
    settings.gemini_api_key = "test-api-key"
    settings.gemini_timeout_ms = 20000

    mock_client = MagicMock()
    mock_client.models.embed_content.return_value.embeddings = [
        MagicMock(values=[0.1] * 16)
    ]

    with patch(
        "app.services.repository_intelligence.embeddings.get_settings",
        return_value=settings,
    ), patch(
        "app.services.repository_intelligence.embeddings.genai.Client",
        return_value=mock_client,
    ):
        provider = GeminiEmbeddingProvider(dimensions=32)

    with pytest.raises(
        RuntimeError,
        match="unexpected embedding dimension",
    ):
        provider.embed_text("hello")


def test_gemini_network_retry_recovers():
    import httpx

    provider = GeminiEmbeddingProvider.__new__(
        GeminiEmbeddingProvider
    )
    provider.model = "test-model"
    provider.dimensions = 128
    provider.client = MagicMock()

    response = MagicMock()
    response.embeddings = [
        MagicMock(values=[0.1] * 128)
    ]

    provider.client.models.embed_content.side_effect = [
        httpx.ConnectError("Temporary network failure"),
        response,
    ]

    with patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:
        result = provider.embed_text("example code")

    assert result == [0.1] * 128
    assert provider.client.models.embed_content.call_count == 2
    sleep.assert_called_once()


def test_gemini_retry_limit_is_bounded():
    import httpx

    provider = GeminiEmbeddingProvider.__new__(
        GeminiEmbeddingProvider
    )
    provider.model = "test-model"
    provider.dimensions = 128
    provider.client = MagicMock()

    provider.client.models.embed_content.side_effect = (
        httpx.ConnectError("Persistent network failure")
    )

    with patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:
        with pytest.raises(httpx.ConnectError):
            provider.embed_text("example code")

    assert provider.client.models.embed_content.call_count == 6
    assert sleep.call_count == 5


def test_gemini_rate_limit_retry():
    from google.genai import errors

    provider = GeminiEmbeddingProvider.__new__(
        GeminiEmbeddingProvider
    )
    provider.model = "test-model"
    provider.dimensions = 128
    provider.client = MagicMock()

    response = MagicMock()
    response.embeddings = [
        MagicMock(values=[0.1] * 128)
    ]

    error = errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Please retry in 45s",
                "status": "RESOURCE_EXHAUSTED",
            }
        },
    )

    provider.client.models.embed_content.side_effect = [
        error,
        response,
    ]

    with patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:
        result = provider.embed_text("example code")

    assert result == [0.1] * 128
    assert provider.client.models.embed_content.call_count == 2
    sleep.assert_called_once()
    assert sleep.call_args.args[0] >= 47
