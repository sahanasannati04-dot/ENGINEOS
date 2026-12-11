
import pytest

from app.services.llm.json_response import parse_json_object

@pytest.mark.parametrize(
    "response",
    [
        '{"action": "direct_answer"}',
        '  {"action": "direct_answer"}  ',
        '```json\n{"action": "direct_answer"}\n```',
        '```\n{"action": "direct_answer"}\n```',
        '```JSON\n{"action": "direct_answer"}\n```',
        '\ufeff{"action": "direct_answer"}',
    ],
)
def test_parse_valid_json(response):
    assert parse_json_object(response) == {
        "action": "direct_answer"
    }

@pytest.mark.parametrize(
    "response",
    [
        "",
        "not JSON",
        '{"action":',
        "[]",
        "null",
        "123",
        '"hello"',
        None,
        'Explanation: {"action": "direct_answer"}',
        '{"action": "direct_answer"} extra text',
    ],
)
def test_reject_invalid_json(response):
    with pytest.raises(ValueError):
        parse_json_object(response)