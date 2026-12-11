
from unittest.mock import MagicMock, patch

from app.services.repository_intelligence.chunker import (
    CodeChunk,
    split_large_chunk,
    MAX_CHUNK_CHARACTERS,
)
from app.services.repository_intelligence.embeddings import (
    EmbeddingRateLimiter,
    GeminiEmbeddingProvider,
)

def make_chunk(content):
    return CodeChunk(
        chunk_id="example.py:1:100",
        path="example.py",
        content=content,
        chunk_type="class",
        symbol_name="Example",
        start_line=1,
        end_line=100,
    )

def test_large_chunk_preserves_all_content():
    content = "example code\n" * 10000
    chunks = split_large_chunk(make_chunk(content))

    assert len(chunks) > 1

    assert all(
        len(chunk.content) <= MAX_CHUNK_CHARACTERS
        for chunk in chunks
    )

    assert "".join(
        chunk.content for chunk in chunks
    ) == content

def test_large_single_line_is_split():
    content = "x" * 15000
    chunks = split_large_chunk(make_chunk(content))

    assert "".join(
        chunk.content for chunk in chunks
    ) == content

    assert all(
        len(chunk.content) <= MAX_CHUNK_CHARACTERS
        for chunk in chunks
    )

def test_small_chunk_is_unchanged():
    chunk = make_chunk("def example(): pass")

    assert split_large_chunk(chunk) == [chunk]

def test_split_chunk_ids_are_unique():
    chunks = split_large_chunk(
        make_chunk("example\n" * 5000)
    )

    assert len({
        chunk.chunk_id for chunk in chunks
    }) == len(chunks)

    assert all(
        chunk.symbol_name == "Example"
        for chunk in chunks
    )

def test_duplicate_embeddings_are_reused():
    provider = GeminiEmbeddingProvider.__new__(
        GeminiEmbeddingProvider
    )

    provider.embed_text = MagicMock(
        return_value=[0.1] * 128
    )

    vectors = provider.embed_texts(
        ["first", "second", "first"]
    )

    assert len(vectors) == 3
    assert provider.embed_text.call_count == 2
    assert vectors[0] == vectors[2]
    assert vectors[0] is not vectors[2]

def test_rate_limiter_spaces_requests():
    limiter = EmbeddingRateLimiter(
        units_per_minute=24000,
        requests_per_minute=90,
    )

    with patch(
        "app.services.repository_intelligence.embeddings.time.monotonic",
        return_value=100.0,
    ), patch(
        "app.services.repository_intelligence.embeddings.time.sleep"
    ) as sleep:

        limiter.acquire("x" * 4000)
        limiter.acquire("x" * 4000)

    sleep.assert_called_once_with(10.0)

def test_rate_limiter_counts_utf8_bytes():
    limiter = EmbeddingRateLimiter()

    with patch(
        "app.services.repository_intelligence.embeddings.time.monotonic",
        return_value=100.0,
    ):
        limiter.acquire("é" * 2000)

    assert limiter.next_request == 110.0
