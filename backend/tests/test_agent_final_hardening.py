from unittest.mock import Mock

from app.services import agent_tool_orchestrator as module


def test_internal_paths_are_removed():
    result = module._sanitize_tool_result({
        "repository_path": "private-path",
        "file_path": "calculator.py",
        "nested": [
            {
                "workspace_path": "private-workspace",
                "api_key": "private-key",
                "content": "return a + b",
            }
        ],
    })

    assert result == {
        "file_path": "calculator.py",
        "nested": [
            {"content": "return a + b"}
        ],
    }


def test_prepare_stops_agent_execution(monkeypatch):
    selection = Mock(return_value={
        "action": "tool_call",
        "tool_name": "prepare_code_modification",
        "arguments": {
            "operation": "prepare",
            "file_path": "calculator.py",
            "modification_request": "Add function",
            "proposed_content": "def example(): pass",
        },
    })

    execution = Mock(return_value={
        "modification_id": 123,
        "status": "prepared",
        "approval_required": True,
        "repository_path": "private-path",
    })

    monkeypatch.setattr(
        module, "select_tool", selection
    )

    monkeypatch.setattr(
        module, "execute_tool", execution
    )

    result = module.run_agent_tool(
        db=object(),
        repository_id=12,
        user_request="Prepare a modification",
    )

    assert selection.call_count == 1
    assert execution.call_count == 1
    assert len(result["steps"]) == 1
    assert result["result"]["modification_id"] == 123
    assert "repository_path" not in result["result"]
