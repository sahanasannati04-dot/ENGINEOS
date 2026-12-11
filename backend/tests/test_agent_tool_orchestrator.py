
from copy import deepcopy
from unittest.mock import patch

from app.services.agent_tool_orchestrator import (
    MAX_AGENT_STEPS,
    run_agent_tool,
)


def test_direct_answer_without_tool():
    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value={"action": "direct_answer"},
    ):
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="What does this project do?",
        )

    assert result == {
        "action": "direct_answer",
        "result": None,
        "steps": [],
    }


def test_single_tool_execution():
    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {
            "query": "booking conflict",
            "limit": 5,
        },
    }

    tool_result = {"matches": [{"path": "hotel/views.py"}]}

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value=tool_result,
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Find booking conflict code.",
        )

    assert result["action"] == "tool_call"
    assert result["tool_name"] == "search_code"
    assert result["result"] == tool_result
    assert len(result["steps"]) == 1

    mock_execute.assert_called_once_with(
        "search_code",
        {
            "query": "booking conflict",
            "limit": 5,
            "db": None,
            "repository_id": 1,
        },
    )


def test_multi_step_tool_execution():
    selections = [
        {
            "action": "tool_call",
            "tool_name": "search_code",
            "arguments": {
                "query": "booking conflict",
                "limit": 5,
            },
        },
        {
            "action": "tool_call",
            "tool_name": "inspect_file",
            "arguments": {
                "file_path": "hotel/views.py",
            },
        },
        {"action": "direct_answer"},
    ]

    tool_results = [
        {"matches": [{"path": "hotel/views.py"}]},
        {
            "path": "hotel/views.py",
            "content": "booking code",
        },
    ]

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=selections,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        side_effect=tool_results,
    ):
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Inspect booking conflict code.",
        )

    assert result["action"] == "tool_call"
    assert result["tool_name"] == "inspect_file"
    assert result["result"] == tool_results[1]
    assert len(result["steps"]) == 2


def test_repeated_identical_tool_call_stops():
    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {
            "query": "booking",
            "limit": 5,
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=[selection, selection],
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value={"matches": []},
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Find booking code.",
        )

    assert len(result["steps"]) == 1
    mock_execute.assert_called_once()


def test_max_agent_steps_is_enforced():
    selections = [
        {
            "action": "tool_call",
            "tool_name": "inspect_file",
            "arguments": {
                "file_path": f"hotel/file_{index}.py",
            },
        }
        for index in range(MAX_AGENT_STEPS + 1)
    ]

    tool_results = [
        {"step": index}
        for index in range(MAX_AGENT_STEPS + 1)
    ]

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=selections,
    ) as mock_select, patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        side_effect=tool_results,
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Inspect the repository.",
        )

    assert result["action"] == "tool_call"
    assert len(result["steps"]) == MAX_AGENT_STEPS
    assert mock_select.call_count == MAX_AGENT_STEPS
    assert mock_execute.call_count == MAX_AGENT_STEPS


def test_repeated_file_inspection_stops():
    selection = {
        "action": "tool_call",
        "tool_name": "inspect_file",
        "arguments": {"path": "hotel/views.py"},
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=[selection, selection],
    ) as mock_select, patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value={"content": "repository source"},
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Inspect the views file.",
        )

    assert result["action"] == "tool_call"
    assert len(result["steps"]) == 1
    assert mock_select.call_count == 2
    mock_execute.assert_called_once()


def test_nonconsecutive_duplicate_tool_stops():
    first = {
        "action": "tool_call",
        "tool_name": "inspect_file",
        "arguments": {"path": "hotel/views.py"},
    }

    second = {
        "action": "tool_call",
        "tool_name": "inspect_file",
        "arguments": {"path": "hotel/models.py"},
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=[first, second, first],
    ) as mock_select, patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        side_effect=[
            {"content": "views source"},
            {"content": "models source"},
        ],
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Inspect views and models.",
        )

    assert result["action"] == "tool_call"
    assert len(result["steps"]) == 2
    assert mock_select.call_count == 3
    assert mock_execute.call_count == 2


def test_duplicate_symbol_inspection_stops():
    selection = {
        "action": "tool_call",
        "tool_name": "inspect_symbol",
        "arguments": {"symbol_name": "Booking"},
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=[selection, selection],
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value={
            "exists": True,
            "matches": [{"symbol_name": "Booking"}],
        },
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Explain the Booking class.",
        )

    assert result["action"] == "tool_call"
    assert len(result["steps"]) == 1
    mock_execute.assert_called_once()


def test_ai_cannot_apply_modification():
    selection = {
        "action": "tool_call",
        "tool_name": "prepare_code_modification",
        "arguments": {
            "operation": "apply",
            "file_path": "hotel/views.py",
            "modification_request": "Apply the change.",
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Apply the change.",
        )

    assert result["action"] == "authenticated_action_required"
    assert result["approval_required"] is True
    assert result["operation"] == "apply"
    mock_execute.assert_not_called()


def test_ai_cannot_rollback_modification():
    selection = {
        "action": "tool_call",
        "tool_name": "prepare_code_modification",
        "arguments": {
            "operation": "rollback",
            "file_path": "hotel/views.py",
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Rollback the change.",
        )

    assert result["action"] == "authenticated_action_required"
    assert result["approval_required"] is True
    assert result["operation"] == "rollback"
    mock_execute.assert_not_called()


def test_ai_cannot_override_database_session():
    trusted_db = object()
    malicious_db = object()

    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {
            "query": "booking",
            "db": malicious_db,
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value={"matches": []},
    ) as mock_execute:
        run_agent_tool(
            db=trusted_db,
            repository_id=1,
            user_request="Search booking code.",
        )

    arguments = mock_execute.call_args.args[1]

    assert arguments["db"] is trusted_db


def test_ai_cannot_override_repository_id():
    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {
            "query": "booking",
            "repository_id": 999,
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value={"matches": []},
    ) as mock_execute:
        run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Search booking code.",
        )

    arguments = mock_execute.call_args.args[1]

    assert arguments["repository_id"] == 1


def test_ai_cannot_override_database_and_repository_together():
    trusted_db = object()
    malicious_db = object()

    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {
            "query": "booking",
            "db": malicious_db,
            "repository_id": 999,
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value={"matches": []},
    ) as mock_execute:
        run_agent_tool(
            db=trusted_db,
            repository_id=1,
            user_request="Search booking code.",
        )

    arguments = mock_execute.call_args.args[1]

    assert arguments["db"] is trusted_db
    assert arguments["repository_id"] == 1


def test_prepare_operation_is_allowed():
    selection = {
        "action": "tool_call",
        "tool_name": "prepare_code_modification",
        "arguments": {
            "operation": "prepare",
            "file_path": "hotel/views.py",
            "proposed_content": "updated",
            "modification_request": "Prepare a change.",
        },
    }

    prepare_result = {
        "operation": "prepare",
        "modification_id": 99,
        "status": "prepared",
        "approval_required": True,
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=[
            selection,
            {"action": "direct_answer"},
        ],
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value=prepare_result,
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Prepare a change.",
        )

    assert result["action"] == "tool_call"
    assert result["tool_name"] == "prepare_code_modification"
    assert result["result"] == prepare_result
    assert len(result["steps"]) == 1

    arguments = mock_execute.call_args.args[1]

    assert arguments["operation"] == "prepare"
    assert arguments["repository_id"] == 1
    assert arguments["db"] is None


def test_unrecognized_modification_operation_is_blocked():
    selection = {
        "action": "tool_call",
        "tool_name": "prepare_code_modification",
        "arguments": {
            "operation": "delete",
            "file_path": "hotel/views.py",
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
    ) as mock_execute:
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Delete a file.",
        )

    assert result["action"] == "operation_blocked"
    assert result["operation"] == "delete"
    mock_execute.assert_not_called()


def test_execution_history_is_passed_to_next_tool_selection():
    selections = [
        {
            "action": "tool_call",
            "tool_name": "search_code",
            "arguments": {
                "query": "booking conflict",
                "limit": 5,
            },
        },
        {
            "action": "tool_call",
            "tool_name": "inspect_file",
            "arguments": {
                "file_path": "hotel/views.py",
            },
        },
        {"action": "direct_answer"},
    ]

    search_result = {
        "matches": [
            {
                "path": "hotel/views.py",
                "symbol_name": "room_has_booking_conflict",
            }
        ],
        "message": "Relevant function found.",
    }

    inspect_result = {
        "path": "hotel/views.py",
        "content": "def room_has_booking_conflict(): pass",
    }

    captured_histories = []
    selection_index = 0

    def fake_select_tool(**kwargs):
        nonlocal selection_index

        captured_histories.append(
            deepcopy(kwargs["execution_history"])
        )

        selection = selections[selection_index]
        selection_index += 1

        return selection

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        side_effect=fake_select_tool,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        side_effect=[search_result, inspect_result],
    ):
        result = run_agent_tool(
            db=None,
            repository_id=1,
            user_request="Find and inspect the booking conflict function.",
        )

    assert result["action"] == "tool_call"
    assert len(result["steps"]) == 2

    assert captured_histories[0] == []

    history = captured_histories[1]

    assert len(history) == 1
    assert history[0]["tool_name"] == "search_code"
    assert history[0]["arguments"] == {
        "query": "booking conflict",
        "limit": 5,
        "repository_id": 1,
    }

    assert "db" not in history[0]["arguments"]
    assert history[0]["step"] == 1

    assert history[0]["result"] == search_result
