
import inspect
from typing import Any

from app.services.tools.registry import get_tool

class ToolExecutionError(Exception):
    """
    Raised when a registered tool cannot be executed.
    """

def execute_tool(
    tool_name: str,
    arguments: dict[str, Any],
) -> Any:
    """
    Validate and execute a registered engineering tool.
    """

    if not isinstance(tool_name, str) or not tool_name.strip():
        raise ToolExecutionError(
            "Tool name cannot be empty."
        )

    if arguments is None:
        arguments = {}

    if not isinstance(arguments, dict):
        raise ToolExecutionError(
            "Tool arguments must be a dictionary."
        )

    tool = get_tool(tool_name)

    if tool is None:
        raise ToolExecutionError(
            f"Tool '{tool_name}' is not registered."
        )

    try:
        inspect.signature(tool).bind(**arguments)

    except (TypeError, ValueError) as exc:
        raise ToolExecutionError(
            f"Invalid arguments for tool '{tool_name}'."
        ) from exc

    try:
        return tool(**arguments)

    except ToolExecutionError:
        raise

    except Exception as exc:
        raise ToolExecutionError(
            f"Tool '{tool_name}' execution failed."
        ) from exc