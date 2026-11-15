
import json
from typing import Any

from app.services.llm.gemini_provider import GeminiProvider
from app.services.tools.tool_schemas import TOOL_SCHEMAS


TOOL_CALLING_SYSTEM_PROMPT = """
You are the tool-selection component of an AI software engineering agent.

Your job is to decide whether the user's request requires
one of the available repository engineering tools.

Available tools:

{tools}

Return ONLY valid JSON.

If a tool is required:

{
  "action": "tool_call",
  "tool_name": "exact_tool_name",
  "arguments": {
    "argument_name": "argument_value"
  }
}

If no tool is required:

{
  "action": "direct_answer"
}

Rules:
- Choose only tools from the provided list.
- Use exact tool names.
- Include only arguments required by the selected tool.
- Use the conversation history to resolve references such as "it",
  "this function", "that bug", or "the conflict check".
- Use the agent execution history to understand which tools have
  already run and what their results revealed.
- Do not repeat a completed tool call when its result already
  provides the required information.
- Use the results of previous tools to choose the next useful step.
- If a previous search identifies a relevant file, inspect that file
  when more implementation detail is needed.
- If the current request refers to repository code discussed earlier,
  select the appropriate repository tool.
- Prefer a repository tool over a direct answer whenever the request
  asks about the behavior, implementation, bug, location, or modification
  of code in the repository.
- For questions asking why repository code is failing or behaving incorrectly,
  prefer prepare_bug_analysis.
- After a code modification has been successfully applied, use
  modification_validation when the request requires verifying that the
  repository still passes its tests.
- modification_validation requires the persisted modification_id returned
  by the code modification workflow.
- Do not invent repository IDs, modification IDs, or filesystem paths.
- Do not execute tools yourself.
- Do not include markdown.
- Do not include explanations outside the JSON.
"""


TOOL_NAME_ALIASES = {
    "code_search": "search_code",
    "repository_inspection": "inspect_repository",
    "file_inspection": "inspect_file",
    "symbol_inspection": "inspect_symbol",
    "test_generation": "generate_test_context",
    "bug_analysis": "prepare_bug_analysis",
    "code_explanation": "prepare_code_explanation",
    "code_modification": "prepare_code_modification",
    "test_execution": "prepare_test_execution",
    "modification_validation": "validate_code_modification",
}


def _normalize_tool_name(
    tool_name: str,
) -> str:
    """
    Convert an AI-facing schema tool name into the
    executable registry tool name.
    """

    return TOOL_NAME_ALIASES.get(
        tool_name,
        tool_name,
    )


def _format_execution_history(
    execution_history: list[dict[str, Any]] | None,
) -> str:
    """
    Format completed agent steps for the next tool-selection request.

    Database sessions are deliberately excluded. Results are converted
    to strings safely and bounded to avoid excessively large prompts.

    Recent steps receive priority when the total history exceeds the
    prompt budget. Retained steps remain in chronological order.
    """

    if not execution_history:
        return ""

    formatted_steps = []

    for index, step in enumerate(execution_history, start=1):
        if not isinstance(step, dict):
            continue

        arguments = step.get("arguments", {})

        if not isinstance(arguments, dict):
            arguments = {}

        safe_arguments = {
            key: value
            for key, value in arguments.items()
            if key != "db"
        }

        formatted_step = {
            "step": index,
            "tool_name": step.get("tool_name"),
            "arguments": safe_arguments,
            "result": step.get("result"),
        }

        try:
            serialized_step = json.dumps(
                formatted_step,
                indent=2,
                default=str,
            )
        except (TypeError, ValueError):
            serialized_step = str(formatted_step)

        if len(serialized_step) > 6000:
            serialized_step = (
                serialized_step[:6000]
                + "\n... result truncated ..."
            )

        formatted_steps.append(serialized_step)

    if not formatted_steps:
        return ""

    total_limit = 16000
    omission_notice = "... older execution steps omitted ..."

    selected_steps = []
    current_length = 0

    # Reserve space for the omission notice and separator.
    content_limit = (
        total_limit - len(omission_notice) - 2
    )

    # Retain the newest steps first.
    for serialized_step in reversed(formatted_steps):
        separator_length = 2 if selected_steps else 0

        required_length = (
            current_length
            + separator_length
            + len(serialized_step)
        )

        if required_length > content_limit:
            break

        selected_steps.append(serialized_step)
        current_length = required_length

    # Restore chronological order.
    selected_steps.reverse()

    if not selected_steps:
        return ""

    history_text = "\n\n".join(selected_steps)

    if len(selected_steps) < len(formatted_steps):
        history_text = (
            omission_notice
            + "\n\n"
            + history_text
        )

    return (
        "Agent execution history:\n"
        f"{history_text}"
    )


def select_tool(
    user_request: str,
    conversation_context: str = "",
    execution_history: list[dict[str, Any]] | None = None,
) -> dict:
    """
    Ask Gemini whether a repository engineering tool is required.

    The AI-facing schema names are normalized into the existing
    executable tool registry names before returning the selection.

    Completed agent execution steps are included so Gemini can
    select the next tool using the results of previous tools.
    """

    if not user_request.strip():
        return {
            "action": "direct_answer",
        }

    tools_text = json.dumps(
        TOOL_SCHEMAS,
        indent=2,
    )

    system_prompt = TOOL_CALLING_SYSTEM_PROMPT.replace(
        "{tools}",
        tools_text,
    )

    provider = GeminiProvider()

    prompt_parts = []

    if conversation_context.strip():
        prompt_parts.append(
            "Conversation history:\n"
            f"{conversation_context}"
        )

    formatted_execution_history = _format_execution_history(
        execution_history
    )

    if formatted_execution_history:
        prompt_parts.append(
            formatted_execution_history
        )

    prompt_parts.append(
        "Current user request:\n"
        f"{user_request}"
    )

    prompt = "\n\n".join(prompt_parts)

    response = provider.generate(
        prompt=prompt,
        system_prompt=system_prompt,
    )

    try:
        result = json.loads(response)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "Gemini returned invalid tool-selection JSON."
        ) from exc

    if result.get("action") not in {
        "tool_call",
        "direct_answer",
    }:
        raise RuntimeError(
            "Gemini returned an invalid tool-selection action."
        )

    if result["action"] == "tool_call":
        if not result.get("tool_name"):
            raise RuntimeError(
                "Gemini did not provide a tool name."
            )

        raw_tool_name = result["tool_name"]

        if not isinstance(
            raw_tool_name,
            str,
        ):
            raise RuntimeError(
                "Gemini returned an invalid tool name."
            )

        normalized_tool_name = _normalize_tool_name(
            raw_tool_name
        )

        valid_tool_names = {
            TOOL_NAME_ALIASES.get(
                tool_name,
                tool_name,
            )
            for tool_name in TOOL_SCHEMAS
        }

        if normalized_tool_name not in valid_tool_names:
            raise RuntimeError(
                "Gemini selected an unknown tool."
            )

        result["tool_name"] = normalized_tool_name

        if not isinstance(
            result.get("arguments"),
            dict,
        ):
            raise RuntimeError(
                "Gemini returned invalid tool arguments."
            )

    return result
