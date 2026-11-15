from types import SimpleNamespace
from unittest.mock import patch

from app.services.repository_intelligence.rag_context import (
    build_rag_context,
)


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_empty_query_returns_empty_context(mock_retrieve):
    result = build_rag_context(
        db=None,
        repository_id=1,
        query="   ",
    )

    assert result.query == "   "
    assert result.chunks == []
    assert result.context_text == ""

    mock_retrieve.assert_not_called()


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_rag_context_passes_correct_arguments(mock_retrieve):
    mock_retrieve.return_value = []

    result = build_rag_context(
        db="fake_db",
        repository_id=42,
        query="authentication logic",
        limit=3,
    )

    assert result.chunks == []
    assert result.context_text == ""

    mock_retrieve.assert_called_once_with(
        db="fake_db",
        repository_id=42,
        query="authentication logic",
        limit=3,
    )


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_rag_context_formats_retrieved_chunk(mock_retrieve):
    chunk = SimpleNamespace(
        path="app/services/auth.py",
        symbol_name="authenticate_user",
        start_line=10,
        end_line=25,
        content="def authenticate_user(): pass",
        relevance_score=0.95,
        distance=0.05,
    )

    mock_retrieve.return_value = [chunk]

    result = build_rag_context(
        db="fake_db",
        repository_id=1,
        query="authentication",
    )

    assert result.query == "authentication"
    assert len(result.chunks) == 1

    assert "### Context 1" in result.context_text
    assert "File: app/services/auth.py:10-25" in result.context_text
    assert "Symbol: authenticate_user" in result.context_text
    assert "Relevance score: 0.9500" in result.context_text
    assert "Vector distance: 0.050000" in result.context_text
    assert "def authenticate_user(): pass" in result.context_text


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_rag_context_uses_anonymous_for_missing_symbol(mock_retrieve):
    chunk = SimpleNamespace(
        path="app/main.py",
        symbol_name=None,
        start_line=None,
        end_line=None,
        content="print('hello')",
        relevance_score=0.80,
        distance=0.20,
    )

    mock_retrieve.return_value = [chunk]

    result = build_rag_context(
        db="fake_db",
        repository_id=1,
        query="main application",
    )

    assert "Symbol: anonymous" in result.context_text
    assert "File: app/main.py" in result.context_text


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_rag_context_handles_empty_results(mock_retrieve):
    mock_retrieve.return_value = []

    result = build_rag_context(
        db="fake_db",
        repository_id=1,
        query="missing functionality",
    )

    assert result.chunks == []
    assert result.context_text == ""


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_rag_context_formats_multiple_chunks_in_order(mock_retrieve):
    chunks = [
        SimpleNamespace(
            path="app/auth.py",
            symbol_name="login",
            start_line=1,
            end_line=10,
            content="login implementation",
            relevance_score=0.95,
            distance=0.05,
        ),
        SimpleNamespace(
            path="app/users.py",
            symbol_name="get_user",
            start_line=15,
            end_line=25,
            content="user retrieval",
            relevance_score=0.85,
            distance=0.15,
        ),
    ]

    mock_retrieve.return_value = chunks

    result = build_rag_context(
        db="fake_db",
        repository_id=1,
        query="user authentication",
    )

    assert len(result.chunks) == 2

    assert "### Context 1" in result.context_text
    assert "### Context 2" in result.context_text

    assert result.context_text.index(
        "app/auth.py"
    ) < result.context_text.index(
        "app/users.py"
    )


@patch(
    "app.services.repository_intelligence.rag_context.retrieve_similar_chunks"
)
def test_rag_context_handles_embedded_code_fences(mock_retrieve):
    content = (
        "before\n"
        "```python\n"
        "print('hello')\n"
        "```\n"
        "after"
    )

    chunk = SimpleNamespace(
        path="app/example.py",
        symbol_name="example",
        start_line=1,
        end_line=8,
        content=content,
        relevance_score=0.95,
        distance=0.05,
    )

    mock_retrieve.return_value = [chunk]

    result = build_rag_context(
        db="fake_db",
        repository_id=1,
        query="example code",
    )

    assert "````text\n" in result.context_text
    assert content in result.context_text
    assert "\n````\n" in result.context_text
