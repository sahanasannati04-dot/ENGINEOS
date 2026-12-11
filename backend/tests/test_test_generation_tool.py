
from unittest.mock import MagicMock, patch

import pytest

from app.services.tools.test_generation_tool import (
    MAX_SOURCE_CONTEXT_CHARS,
    generate_test_context,
)


@pytest.fixture
def source_result():
    return {
        "exists": True,
        "matches": [
            {
                "path": "app/services/example.py",
                "symbol_name": "calculate_total",
                "start_line": 10,
                "end_line": 15,
                "content": (
                    "def calculate_total(a, b):\n"
                    "    return a + b"
                ),
            }
        ],
    }


def test_generate_test_context_generates_pytest_tests(source_result):
    generated_code = (
        "def test_calculate_total():\n"
        "    assert calculate_total(2, 3) == 5"
    )

    mock_provider = MagicMock()
    mock_provider.generate.return_value = generated_code

    with (
        patch(
            "app.services.tools.test_generation_tool.inspect_symbol",
            return_value=source_result,
        ) as mock_inspect,
        patch(
            "app.services.tools.test_generation_tool.GeminiProvider",
            return_value=mock_provider,
        ),
    ):
        result = generate_test_context(
            db=None,
            repository_id=1,
            target="calculate_total",
        )

    mock_inspect.assert_called_once_with(
        db=None,
        repository_id=1,
        symbol_name="calculate_total",
    )

    mock_provider.generate.assert_called_once()

    assert result["exists"] is True
    assert result["repository_id"] == 1
    assert result["target"] == "calculate_total"
    assert "def calculate_total(a, b):" in result["test_context"]
    assert result["generated_tests"] == generated_code


def test_generate_test_context_returns_empty_for_missing_target():
    with (
        patch(
            "app.services.tools.test_generation_tool.inspect_symbol",
            return_value={"exists": False, "matches": []},
        ),
        patch(
            "app.services.tools.test_generation_tool.GeminiProvider",
        ) as mock_provider,
    ):
        result = generate_test_context(
            db=None,
            repository_id=1,
            target="missing_function",
        )

    mock_provider.assert_not_called()

    assert result == {
        "repository_id": 1,
        "target": "missing_function",
        "exists": False,
        "test_context": "",
        "generated_tests": "",
    }


@pytest.mark.parametrize(
    "target",
    [
        "",
        "   ",
        None,
        123,
    ],
)
def test_generate_test_context_rejects_invalid_target(target):
    with (
        patch(
            "app.services.tools.test_generation_tool.inspect_symbol",
        ) as mock_inspect,
        patch(
            "app.services.tools.test_generation_tool.GeminiProvider",
        ) as mock_provider,
    ):
        with pytest.raises(
            ValueError,
            match="Test generation target cannot be empty",
        ):
            generate_test_context(
                db=None,
                repository_id=1,
                target=target,
            )

    mock_inspect.assert_not_called()
    mock_provider.assert_not_called()


def test_generate_test_context_strips_target_whitespace():
    with (
        patch(
            "app.services.tools.test_generation_tool.inspect_symbol",
            return_value={"exists": False, "matches": []},
        ) as mock_inspect,
    ):
        result = generate_test_context(
            db=None,
            repository_id=1,
            target="  calculate_total  ",
        )

    mock_inspect.assert_called_once_with(
        db=None,
        repository_id=1,
        symbol_name="calculate_total",
    )

    assert result["target"] == "calculate_total"


def test_generate_test_context_rejects_empty_ai_response(source_result):
    mock_provider = MagicMock()
    mock_provider.generate.return_value = "   "

    with (
        patch(
            "app.services.tools.test_generation_tool.inspect_symbol",
            return_value=source_result,
        ),
        patch(
            "app.services.tools.test_generation_tool.GeminiProvider",
            return_value=mock_provider,
        ),
    ):
        with pytest.raises(
            RuntimeError,
            match="empty generated tests",
        ):
            generate_test_context(
                db=None,
                repository_id=1,
                target="calculate_total",
            )


def test_generate_test_context_truncates_large_source_context():
    large_content = "x" * (MAX_SOURCE_CONTEXT_CHARS + 1000)

    result_data = {
        "exists": True,
        "matches": [
            {
                "path": "app/example.py",
                "symbol_name": "large_function",
                "start_line": 1,
                "end_line": 100,
                "content": large_content,
            }
        ],
    }

    mock_provider = MagicMock()
    mock_provider.generate.return_value = (
        "def test_large_function():\n    pass"
    )

    with (
        patch(
            "app.services.tools.test_generation_tool.inspect_symbol",
            return_value=result_data,
        ),
        patch(
            "app.services.tools.test_generation_tool.GeminiProvider",
            return_value=mock_provider,
        ),
    ):
        result = generate_test_context(
            db=None,
            repository_id=1,
            target="large_function",
        )

    assert len(result["test_context"]) <= (
        MAX_SOURCE_CONTEXT_CHARS
        + len("\n\n[Source context truncated.]")
    )

    assert "[Source context truncated.]" in result["test_context"]
