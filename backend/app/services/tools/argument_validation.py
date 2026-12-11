from typing import Any

from app.services.tools.tool_schemas import TOOL_SCHEMAS
from app.services.tools.executor import ToolExecutionError

SCHEMA_NAMES = {
    "search_code": "code_search",
    "inspect_repository": "repository_inspection",
    "inspect_file": "file_inspection",
    "inspect_symbol": "symbol_inspection",
    "generate_test_context": "test_generation",
    "prepare_bug_analysis": "bug_analysis",
    "prepare_code_explanation": "code_explanation",
    "prepare_code_modification": "code_modification",
    "prepare_test_execution": "test_execution",
}

ARGUMENT_ALIASES = {
    "inspect_file": {"file_path": "path"},
    "prepare_bug_analysis": {"target": "bug_description"},
    "prepare_code_explanation": {"target": "symbol_name"},
}

def validate_agent_arguments(
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Validate arguments at the AI execution boundary."""

    schema_name = SCHEMA_NAMES.get(tool_name)

    if schema_name is None:
        raise ToolExecutionError(
            "The selected tool is not available to the AI agent."
        )

    if not isinstance(arguments, dict):
        raise ToolExecutionError("Invalid tool arguments.")

    normalized = dict(arguments)

    for old_name, new_name in ARGUMENT_ALIASES.get(
        tool_name, {}
    ).items():
        if old_name in normalized:
            if new_name in normalized:
                raise ToolExecutionError(
                    "Conflicting tool arguments."
                )

            normalized[new_name] = normalized.pop(old_name)

    parameters = TOOL_SCHEMAS[schema_name]["parameters"]
    properties = parameters["properties"]

    allowed = set(properties) | {"db"}

    if set(normalized) - allowed:
        raise ToolExecutionError(
            "Unsupported tool arguments."
        )

    for name in parameters.get("required", []):
        if name not in normalized:
            raise ToolExecutionError(
                "A required tool argument is missing."
            )

    for name, value in normalized.items():
        if name == "db":
            continue

        definition = properties[name]
        expected = definition["type"]

        if expected == "string":
            if not isinstance(value, str):
                raise ToolExecutionError(
                    "Invalid string tool argument."
                )

            # Empty proposed content is valid when a user
            # explicitly wants to empty a file.
            if name != "proposed_content" and not value.strip():
                raise ToolExecutionError(
                    "A tool argument cannot be blank."
                )

        elif expected == "integer":
            if type(value) is not int:
                raise ToolExecutionError(
                    "Invalid integer tool argument."
                )

            if name == "repository_id" and value < 1:
                raise ToolExecutionError(
                    "Invalid repository identifier."
                )

            if (
                "minimum" in definition
                and value < definition["minimum"]
            ):
                raise ToolExecutionError(
                    "Tool argument is below its allowed range."
                )

            if (
                "maximum" in definition
                and value > definition["maximum"]
            ):
                raise ToolExecutionError(
                    "Tool argument exceeds its allowed range."
                )

        if (
            "enum" in definition
            and value not in definition["enum"]
        ):
            raise ToolExecutionError(
                "Unsupported tool argument value."
            )

    if tool_name == "prepare_code_modification":
        operation = normalized.get("operation", "context")

        if operation == "context":
            if (
                "file_path" in normalized
                or "proposed_content" in normalized
            ):
                raise ToolExecutionError(
                    "Proposal preparation must be explicit."
                )

        elif operation == "prepare":
            if (
                "file_path" not in normalized
                or "proposed_content" not in normalized
            ):
                raise ToolExecutionError(
                    "Preparation requires a file path "
                    "and proposed content."
                )

    return normalized
