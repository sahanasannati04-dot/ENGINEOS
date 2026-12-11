
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services.tools.symbol_inspection_tool import (
    inspect_symbol,
)
from app.services.tools.executor import (
    ToolExecutionError,
    execute_tool,
)

def make_chunk():
    return SimpleNamespace(
        path="src/requests/sessions.py",
        chunk_type="class",
        symbol_name="Session",
        start_line=1,
        end_line=20,
        content="class Session: pass",
    )

def test_inspect_symbol_without_file_path():
    db = MagicMock()
    db.scalars.return_value = [make_chunk()]

    result = inspect_symbol(
        db=db,
        repository_id=10,
        symbol_name="Session",
    )

    assert result["exists"] is True
    assert result["match_count"] == 1
    assert result["repository_id"] == 10

@pytest.mark.parametrize(
    "file_path",
    [
        "src/requests/sessions.py",
        r"src\requests\sessions.py",
        "./src/requests/sessions.py",
    ],
)
def test_inspect_symbol_accepts_file_path(file_path):
    db = MagicMock()
    db.scalars.return_value = [make_chunk()]

    result = execute_tool(
        "inspect_symbol",
        {
            "db": db,
            "repository_id": 10,
            "symbol_name": "Session",
            "file_path": file_path,
        },
    )

    assert result["exists"] is True
    assert result["match_count"] == 1

    statement = db.scalars.call_args.args[0]
    parameters = statement.compile().params

    assert 10 in parameters.values()
    assert "Session" in parameters.values()

    assert any(
        isinstance(value, list)
        and "src/requests/sessions.py" in value
        for value in parameters.values()
    )

@pytest.mark.parametrize(
    "file_path",
    [
        "../secret.py",
        "/etc/passwd",
        r"C:\Windows\secret.py",
        r"..\secret.py",
        "",
        "bad\x00path.py",
    ],
)
def test_inspect_symbol_rejects_invalid_paths(file_path):
    db = MagicMock()

    with pytest.raises(ValueError):
        inspect_symbol(
            db=db,
            repository_id=10,
            symbol_name="Session",
            file_path=file_path,
        )

    db.scalars.assert_not_called()

def test_executor_rejects_unknown_arguments():
    db = MagicMock()

    with pytest.raises(ToolExecutionError):
        execute_tool(
            "inspect_symbol",
            {
                "db": db,
                "repository_id": 10,
                "symbol_name": "Session",
                "unexpected_argument": True,
            },
        )

    db.scalars.assert_not_called()

def test_executor_rejects_missing_arguments():
    db = MagicMock()

    with pytest.raises(ToolExecutionError):
        execute_tool(
            "inspect_symbol",
            {
                "db": db,
                "repository_id": 10,
            },
        )

    db.scalars.assert_not_called()

def test_inspect_symbol_returns_no_matches():
    db = MagicMock()
    db.scalars.return_value = []

    result = inspect_symbol(
        db=db,
        repository_id=10,
        symbol_name="UnknownSymbol",
    )

    assert result["exists"] is False
    assert result["matches"] == []
    assert result["match_count"] == 0