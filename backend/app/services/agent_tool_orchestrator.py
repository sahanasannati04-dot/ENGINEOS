
from __future__ import annotations

from typing import Any
import logging
from time import perf_counter

logger = logging.getLogger("engineos.performance")

from app.services.tool_calling_service import select_tool
from app.services.tools.executor import execute_tool, ToolExecutionError
from app.services.tools.argument_validation import validate_agent_arguments


MAX_AGENT_STEPS = 5
MAX_ARGUMENT_CORRECTIONS = 1

STATE_CHANGING_TOOL = "prepare_code_modification"

BLOCKED_OPERATIONS = {
    "apply",
    "rollback",
}

ALLOWED_MODIFICATION_OPERATIONS = {
    "context",
    "prepare",
}


def _sanitize_tool_result(value):
    blocked = {
        "repository_path",
        "workspace_path",
        "absolute_path",
        "api_key",
        "gemini_api_key",
        "password",
        "jwt_secret_key",
        "access_token",
        "refresh_token",
        "authorization",
        "credentials",
        "secret",
        "db",
    }

    if isinstance(value, dict):
        return {
            key: _sanitize_tool_result(item)
            for key, item in value.items()
            if str(key).lower() not in blocked
        }

    if isinstance(value, list):
        return [
            _sanitize_tool_result(item)
            for item in value
        ]

    if isinstance(value, tuple):
        return tuple(
            _sanitize_tool_result(item)
            for item in value
        )

    return value


def _is_terminal_repeated_search(
    tool_name: str,
    result: Any,
) -> bool:
    if tool_name != "search_code":
        return False

    if isinstance(result, list):
        return True

    if not isinstance(result, dict):
        return False

    return "matches" in result


def _is_same_selection(
    first: dict[str, Any] | None,
    second: dict[str, Any],
) -> bool:
    if first is None:
        return False

    return first == second


def _build_selection(
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    return {
        "action": "tool_call",
        "tool_name": tool_name,
        "arguments": {
            key: value
            for key, value in arguments.items()
            if key != "db"
        },
    }


def run_agent_tool(
    db: Any,
    repository_id: int,
    user_request: str,
    conversation_context: str = "",
) -> dict[str, Any]:
    """
    Run the multi-step AI tool workflow.

    The AI may inspect repository context and prepare modification
    proposals. Applying and rolling back modifications are restricted
    to separate authenticated user actions.
    """

    steps: list[dict[str, Any]] = []

    previous_selection: dict[str, Any] | None = None
    previous_result: Any = None

    seen_read_only_selections = []
    agent_started = perf_counter()
    argument_corrections = 0
    correction_feedback = ""

    for selection_index in range(
        MAX_AGENT_STEPS + MAX_ARGUMENT_CORRECTIONS
    ):
        if (
            selection_index
            >= MAX_AGENT_STEPS + argument_corrections
            or len(steps) >= MAX_AGENT_STEPS
        ):
            break
        selection_started = perf_counter()
        selection_kwargs = {
            "user_request": user_request,
            "conversation_context": conversation_context,
            "execution_history": steps,
        }

        if correction_feedback:
            selection_kwargs["correction_feedback"] = (
                correction_feedback
            )

        selection = select_tool(**selection_kwargs)
        correction_feedback = ""


        logger.info(
            "Agent tool selection: %.3fs",
            perf_counter() - selection_started,
        )

        if not isinstance(selection, dict):
            return {
                "action": "direct_answer",
                "result": selection,
                "steps": steps,
            }

        if selection.get("action") == "direct_answer":
            if not steps:
                return {
                    "action": "direct_answer",
                    "result": selection.get("result"),
                    "steps": [],
                }

            return {
                "action": "tool_call",
                "tool_name": steps[-1]["tool_name"],
                "result": steps[-1]["result"],
                "steps": steps,
            }

        if selection.get("action") != "tool_call":
            return {
                "action": selection.get("action"),
                "result": selection.get("result"),
                "steps": steps,
            }

        tool_name = selection.get("tool_name")

        if not isinstance(tool_name, str):
            raise ValueError(
                "Tool selection did not contain a valid tool name."
            )

        raw_arguments = selection.get("arguments")

        if not isinstance(raw_arguments, dict):
            raise ToolExecutionError(
                "Invalid tool arguments."
            )

        # Never trust database sessions or repository identifiers
        # supplied by the AI model.
        arguments = dict(raw_arguments)
        arguments["db"] = db
        arguments["repository_id"] = repository_id

        operation = arguments.get("operation")

        if (
            tool_name == STATE_CHANGING_TOOL
            and operation is not None
            and not isinstance(operation, str)
        ):
            raise ToolExecutionError(
                "Invalid modification operation."
            )

        # The AI cannot apply or roll back modifications.
        if (
            tool_name == STATE_CHANGING_TOOL
            and operation in BLOCKED_OPERATIONS
        ):
            return {
                "action": "authenticated_action_required",
                "approval_required": True,
                "message": (
                    "Applying and rolling back code modifications "
                    "require a separate authenticated user action."
                ),
                "tool_name": tool_name,
                "operation": operation,
                "steps": steps,
            }

        # Reject unexpected modification operations.
        if (
            tool_name == STATE_CHANGING_TOOL
            and operation is not None
            and operation not in ALLOWED_MODIFICATION_OPERATIONS
        ):
            return {
                "action": "operation_blocked",
                "message": (
                    "Only context inspection and proposal preparation "
                    "are supported by the AI modification tool."
                ),
                "tool_name": tool_name,
                "operation": operation,
                "steps": steps,
            }

        try:
            arguments = validate_agent_arguments(
                tool_name,
                arguments,
            )
        except ToolExecutionError as exc:
            # Validation errors contain fixed, safe messages.
            # Never log raw arguments or proposed source code.
            logger.warning(
                "Agent argument validation rejected: %s",
                str(exc),
            )

            # Only retry before execution. Never retry an
            # operation that may already have changed state.
            if (
                argument_corrections
                >= MAX_ARGUMENT_CORRECTIONS
            ):
                raise

            # Do not retry after a proposal has been prepared.
            if any(
                step["tool_name"] == STATE_CHANGING_TOOL
                and step["arguments"].get("operation")
                == "prepare"
                for step in steps
            ):
                raise

            argument_corrections += 1

            correction_feedback = (
                "The previous tool arguments were rejected: "
                + str(exc)
                + " No rejected tool was executed. "
                "Use the exact supported arguments. "
                "For a modification proposal, explicitly "
                "select operation=prepare and include "
                "file_path and complete proposed_content. "
                "For context, omit both fields. "
                "Inspect the target file first if necessary. "
                "Never apply or roll back modifications."
            )

            logger.info(
                "Agent argument correction attempt %s/%s",
                argument_corrections,
                MAX_ARGUMENT_CORRECTIONS,
            )
            continue

        current_selection = _build_selection(
            tool_name,
            arguments,
        )

        # Stop when the model repeats a terminal code search.
        if (
            _is_same_selection(
                previous_selection,
                current_selection,
            )
            and _is_terminal_repeated_search(
                tool_name,
                previous_result,
            )
        ):
            return {
                "action": "tool_call",
                "tool_name": steps[-1]["tool_name"],
                "result": steps[-1]["result"],
                "steps": steps,
            }

        # Avoid repeated read-only operations anywhere in
        # the current execution history.
        if tool_name != STATE_CHANGING_TOOL:
            if current_selection in seen_read_only_selections:
                logger.info(
                    "Duplicate read-only tool stopped: %s",
                    tool_name,
                )
                return {
                    "action": "tool_call",
                    "tool_name": steps[-1]["tool_name"],
                    "result": steps[-1]["result"],
                    "steps": steps,
                }

            seen_read_only_selections.append(current_selection)

        tool_started = perf_counter()

        result = execute_tool(
            tool_name,
            arguments,
        )

        result = _sanitize_tool_result(result)

        step = {
            "step": len(steps) + 1,
            "tool_name": tool_name,
            "arguments": {
                key: value
                for key, value in arguments.items()
                if key != "db"
            },
            "result": result,
        }

        steps.append(step)

        logger.info(
            "Agent tool %s: %.3fs; cumulative: %.3fs",
            tool_name,
            perf_counter() - tool_started,
            perf_counter() - agent_started,
        )

        if (
            tool_name == STATE_CHANGING_TOOL
            and arguments.get("operation") == "prepare"
        ):
            return {
                "action": "tool_call",
                "tool_name": tool_name,
                "result": result,
                "steps": steps,
            }

        previous_selection = current_selection
        previous_result = result

    if steps:
        return {
            "action": "tool_call",
            "tool_name": steps[-1]["tool_name"],
            "result": steps[-1]["result"],
            "steps": steps,
        }

    return {
        "action": "direct_answer",
        "result": None,
        "steps": [],
    }
