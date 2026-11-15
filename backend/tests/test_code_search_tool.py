from types import SimpleNamespace
from unittest.mock import patch

from app.services.tools.code_search_tool import search_code


@patch("app.services.tools.code_search_tool.retrieve_similar_chunks")
def test_empty_query_returns_empty_list(mock_retrieve):
    result = search_code(
        db=None,
        repository_id=1,
        query="   ",
    )

    assert result == []
    mock_retrieve.assert_not_called()


@patch("app.services.tools.code_search_tool.retrieve_similar_chunks")
def test_search_code_passes_correct_arguments(mock_retrieve):
    mock_retrieve.return_value = []

    result = search_code(
        db="fake_db",
        repository_id=42,
        query="authentication logic",
        limit=3,
    )

    assert result == []

    mock_retrieve.assert_called_once_with(
        db="fake_db",
        repository_id=42,
        query="authentication logic",
        limit=3,
    )


@patch("app.services.tools.code_search_tool.retrieve_similar_chunks")
def test_search_code_formats_retrieved_chunks(mock_retrieve):
    chunk = SimpleNamespace(
        path="app/services/auth.py",
        symbol_name="authenticate_user",
        start_line=10,
        end_line=25,
        chunk_type="function",
        content="def authenticate_user(): pass",
        relevance_score=0.95,
    )

    mock_retrieve.return_value = [chunk]

    result = search_code(
        db="fake_db",
        repository_id=1,
        query="authentication",
    )

    assert result == [
        {
            "path": "app/services/auth.py",
            "symbol_name": "authenticate_user",
            "start_line": 10,
            "end_line": 25,
            "chunk_type": "function",
            "content": "def authenticate_user(): pass",
            "relevance_score": 0.95,
        }
    ]


@patch("app.services.tools.code_search_tool.retrieve_similar_chunks")
def test_search_code_returns_empty_list_when_no_matches(mock_retrieve):
    mock_retrieve.return_value = []

    result = search_code(
        db="fake_db",
        repository_id=1,
        query="nonexistent functionality",
    )

    assert result == []


@patch("app.services.tools.code_search_tool.retrieve_similar_chunks")
def test_search_code_preserves_multiple_results(mock_retrieve):
    chunks = [
        SimpleNamespace(
            path="app/auth.py",
            symbol_name="login",
            start_line=1,
            end_line=10,
            chunk_type="function",
            content="login implementation",
            relevance_score=0.95,
        ),
        SimpleNamespace(
            path="app/users.py",
            symbol_name="get_user",
            start_line=15,
            end_line=25,
            chunk_type="function",
            content="user retrieval",
            relevance_score=0.80,
        ),
    ]

    mock_retrieve.return_value = chunks

    result = search_code(
        db="fake_db",
        repository_id=5,
        query="user authentication",
    )

    assert len(result) == 2
    assert result[0]["symbol_name"] == "login"
    assert result[1]["symbol_name"] == "get_user"