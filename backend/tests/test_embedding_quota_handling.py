
from unittest.mock import Mock, patch

import pytest
from google.genai import errors

from app.services.repository_intelligence.embeddings import (
    GeminiEmbeddingProvider,
    _get_retry_delay,
    _is_daily_quota_exhausted,
)

@pytest.mark.parametrize(
    "message, expected",
    [
        ("Please retry in 45s.", 45),
        ("Please retry in 2m30s.", 150),
        ("Please retry in 13h24m49s.", 48289),
        ("Please retry in 1h.", 3600),
        ("Please retry in 45.5s.", 45.5),
        ("No retry information", None),
        ("{'retryDelay': '48289s'}", 48289),
    ],
)
def test_retry_delay_parsing(message, expected):
    assert _get_retry_delay(
        RuntimeError(message)
    ) == expected

@pytest.mark.parametrize(
    "message",
    [
        "Embed content requests per day limit exceeded",
        "EmbedContentRequestsPerDayPerProjectPerModel-FreeTier",
        "Daily quota exhausted",
        "requests_per_day exceeded",
    ],
)
def test_daily_quota_detection(message):
    assert _is_daily_quota_exhausted(
        RuntimeError(message)
    )

def test_temporary_rate_limit_is_not_daily_quota():
    assert not _is_daily_quota_exhausted(
        RuntimeError("Requests per minute exceeded")
    )

def make_provider():
    provider = GeminiEmbeddingProvider.__new__(
        GeminiEmbeddingProvider
    )

    provider.model = "gemini-embedding-2"
    provider.dimensions = 128
    provider.client = Mock()

    return provider

def make_error(message):
    return errors.APIError(
        429,
        {
            "error": {
                "code": 429,
                "message": message,
                "status": "RESOURCE_EXHAUSTED",
            }
        },
    )

def test_daily_quota_stops_without_retrying():
    provider = make_provider()

    provider.client.models.embed_content.side_effect = (
        make_error(
            "Requests per day limit exceeded. "
            "Please retry in 13h24m49s."
        )
    )

    with patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:
        with pytest.raises(errors.APIError):
            provider._embed_with_retry("sample code")

    sleep.assert_not_called()

    assert (
        provider.client.models.embed_content.call_count
        == 1
    )

def test_long_retry_delay_stops_immediately():
    provider = make_provider()

    provider.client.models.embed_content.side_effect = (
        make_error("Please retry in 2h.")
    )

    with patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:
        with pytest.raises(errors.APIError):
            provider._embed_with_retry("sample code")

    sleep.assert_not_called()

    assert (
        provider.client.models.embed_content.call_count
        == 1
    )

def test_temporary_rate_limit_can_recover():
    provider = make_provider()
    response = Mock()

    provider.client.models.embed_content.side_effect = [
        make_error(
            "Requests per minute exceeded. "
            "Please retry in 10s."
        ),
        response,
    ]

    with patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:
        result = provider._embed_with_retry("sample code")

    assert result is response
    sleep.assert_called_once()

    assert (
        provider.client.models.embed_content.call_count
        == 2
    )