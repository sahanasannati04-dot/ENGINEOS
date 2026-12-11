import json
from unittest.mock import patch

import pytest

from app.services.agent_tool_orchestrator import (
    run_agent_tool,
)
from app.services.tools.executor import ToolExecutionError
from app.services.tools.argument_validation import (
    validate_agent_arguments,
)
from app.services.tool_calling_service import select_tool


ORCHESTRATOR = "app.services.agent_tool_orchestrator"


def proposal_selection(operation=None):
    arguments = {
        "modification_request": "Prepare calculator change.",
        "file_path": "calculator.py",
        "proposed_content": "def add(a, b): return a - b",
    }

    if operation is not None:
        arguments["operation"] = operation

    return {
        "action": "tool_call",
        "tool_name": "prepare_code_modification",
        "arguments": arguments,
    }


def prepared_result():
    return {
        "operation": "prepare",
        "modification_id": 99,
        "status": "prepared",
        "approval_required": True,
    }


@pytest.mark.parametrize("operation", [None, "context"])
def test_invalid_proposal_arguments_are_corrected(operation):
    with patch(
        ORCHESTRATOR + ".select_tool",
        side_effect=[
            proposal_selection(operation),
            proposal_selection("prepare"),
            {"action": "direct_answer"},
        ],
    ) as selection, patch(
        ORCHESTRATOR + ".execute_tool",
        return_value=prepared_result(),
    ) as execution:
        result = run_agent_tool(
            db=None,
            repository_id=12,
            user_request="Prepare a calculator proposal.",
        )

    assert selection.call_count == 2
    assert execution.call_count == 1
    assert len(result["steps"]) == 1
    assert result["result"]["approval_required"] is True

    feedback = selection.call_args_list[1].kwargs[
        "correction_feedback"
    ]

    assert "Proposal preparation must be explicit" in feedback
    assert execution.call_args.args[1]["operation"] == "prepare"
    assert execution.call_args.args[1]["repository_id"] == 12


def test_repeated_invalid_arguments_fail_safely():
    with patch(
        ORCHESTRATOR + ".select_tool",
        return_value=proposal_selection(),
    ) as selection, patch(
        ORCHESTRATOR + ".execute_tool",
    ) as execution:
        with pytest.raises(ToolExecutionError):
            run_agent_tool(
                db=None,
                repository_id=12,
                user_request="Prepare a calculator proposal.",
            )

    assert selection.call_count == 2
    execution.assert_not_called()


@pytest.mark.parametrize("operation", ["apply", "rollback"])
def test_correction_cannot_bypass_human_approval(operation):
    with patch(
        ORCHESTRATOR + ".select_tool",
        side_effect=[
            proposal_selection(),
            proposal_selection(operation),
        ],
    ), patch(
        ORCHESTRATOR + ".execute_tool",
    ) as execution:
        result = run_agent_tool(
            db=None,
            repository_id=12,
            user_request="Prepare a calculator proposal.",
        )

    assert result["action"] == "authenticated_action_required"
    assert result["approval_required"] is True
    execution.assert_not_called()


def test_correction_preserves_trusted_repository_and_db():
    trusted_db = object()
    corrected = proposal_selection("prepare")
    corrected["arguments"]["repository_id"] = 999
    corrected["arguments"]["db"] = "untrusted"

    with patch(
        ORCHESTRATOR + ".select_tool",
        side_effect=[
            proposal_selection(),
            corrected,
            {"action": "direct_answer"},
        ],
    ), patch(
        ORCHESTRATOR + ".execute_tool",
        return_value=prepared_result(),
    ) as execution:
        run_agent_tool(
            db=trusted_db,
            repository_id=12,
            user_request="Prepare a calculator proposal.",
        )

    arguments = execution.call_args.args[1]
    assert arguments["repository_id"] == 12
    assert arguments["db"] is trusted_db


def test_execution_failure_is_not_retried():
    with patch(
        ORCHESTRATOR + ".select_tool",
        return_value=proposal_selection("prepare"),
    ) as selection, patch(
        ORCHESTRATOR + ".execute_tool",
        side_effect=ToolExecutionError("Execution failed."),
    ) as execution:
        with pytest.raises(ToolExecutionError):
            run_agent_tool(
                db=None,
                repository_id=12,
                user_request="Prepare a calculator proposal.",
            )

    selection.assert_called_once()
    execution.assert_called_once()

def test_no_argument_retry_after_successful_preparation():
    with patch(
        ORCHESTRATOR + ".select_tool",
        side_effect=[
            proposal_selection("prepare"),
            proposal_selection(),
        ],
    ) as selection, patch(
        ORCHESTRATOR + ".execute_tool",
        return_value=prepared_result(),
    ) as execution:
        result = run_agent_tool(
            db=None,
            repository_id=12,
            user_request="Prepare a calculator proposal.",
        )

    assert selection.call_count == 1
    assert execution.call_count == 1
    assert result["action"] == "tool_call"
    assert result["result"] == prepared_result()
    assert len(result["steps"]) == 1



def test_validator_still_requires_explicit_preparation():
    arguments = proposal_selection()["arguments"]
    arguments["repository_id"] = 12

    with pytest.raises(
        ToolExecutionError,
        match="Proposal preparation must be explicit",
    ):
        validate_agent_arguments(
            "prepare_code_modification",
            arguments,
        )


def test_correction_feedback_reaches_provider():
    with patch(
        "app.services.tool_calling_service.GeminiProvider"
    ) as provider:
        provider.return_value.generate.return_value = (
            json.dumps(proposal_selection("prepare"))
        )

        result = select_tool(
            user_request="Prepare a calculator proposal.",
            correction_feedback=(
                "Proposal preparation must be explicit."
            ),
        )

    system_prompt = (
        provider.return_value.generate.call_args.kwargs[
            "system_prompt"
        ]
    )

    assert "Application argument correction feedback" in system_prompt
    assert "Proposal preparation must be explicit" in system_prompt
    assert result["arguments"]["operation"] == "prepare"
