
import inspect
from unittest.mock import patch

import pytest

from app.services.tools.argument_validation import (
    SCHEMA_NAMES,
    validate_agent_arguments,
)
from app.services.tools.tool_schemas import TOOL_SCHEMAS
from app.services.tools.registry import TOOL_REGISTRY
from app.services.tools.executor import ToolExecutionError
from app.services.agent_tool_orchestrator import run_agent_tool

@pytest.mark.parametrize(
    "tool_name",
    list(TOOL_REGISTRY),
)
def test_schema_matches_registered_signature(tool_name):
    tool = TOOL_REGISTRY[tool_name]
    signature = inspect.signature(tool)

    schema = TOOL_SCHEMAS[SCHEMA_NAMES[tool_name]]
    parameters = schema["parameters"]
    properties = parameters["properties"]

    assert set(properties).issubset(signature.parameters)

    required = {
        name
        for name, parameter in signature.parameters.items()
        if parameter.default is inspect.Parameter.empty
        and name != "db"
    }

    assert required == set(parameters["required"])

    for name, definition in properties.items():
        if "default" in definition:
            assert (
                signature.parameters[name].default
                == definition["default"]
            )

def test_every_registered_tool_has_a_schema():
    assert set(SCHEMA_NAMES) == set(TOOL_REGISTRY)
    assert set(SCHEMA_NAMES.values()) == set(TOOL_SCHEMAS)

@pytest.mark.parametrize(
    "tool_name, old_name, new_name",
    [
        ("inspect_file", "file_path", "path"),
        ("prepare_bug_analysis", "target", "bug_description"),
        ("prepare_code_explanation", "target", "symbol_name"),
    ],
)
def test_legacy_argument_normalization(
    tool_name,
    old_name,
    new_name,
):
    result = validate_agent_arguments(
        tool_name,
        {
            "db": None,
            "repository_id": 10,
            old_name: "example",
        },
    )

    assert result[new_name] == "example"
    assert old_name not in result

@pytest.mark.parametrize(
    "arguments",
    [
        {"query": 123},
        {"query": ""},
        {"query": "   "},
        {"query": "Session", "limit": True},
        {"query": "Session", "limit": 0},
        {"query": "Session", "limit": -1},
        {"query": "Session", "limit": 51},
        {"query": "Session", "limit": "5"},
        {"query": "Session", "unexpected": "value"},
        {},
    ],
)
def test_invalid_search_arguments_are_rejected(arguments):
    with pytest.raises(ToolExecutionError):
        validate_agent_arguments(
            "search_code",
            {
                "db": None,
                "repository_id": 10,
                **arguments,
            },
        )

def test_conflicting_argument_aliases_are_rejected():
    with pytest.raises(ToolExecutionError):
        validate_agent_arguments(
            "inspect_file",
            {
                "db": None,
                "repository_id": 10,
                "path": "a.py",
                "file_path": "b.py",
            },
        )

@pytest.mark.parametrize(
    "field",
    [
        "original_content",
        "applied_content",
        "modification_id",
        "diff",
    ],
)
def test_internal_modification_fields_are_rejected(field):
    with pytest.raises(ToolExecutionError):
        validate_agent_arguments(
            "prepare_code_modification",
            {
                "db": None,
                "repository_id": 10,
                "modification_request": "Update function",
                field: "untrusted",
            },
        )

@pytest.mark.parametrize(
    "operation",
    ["apply", "rollback", "delete", None, []],
)
def test_invalid_modification_operations(operation):
    with pytest.raises(ToolExecutionError):
        validate_agent_arguments(
            "prepare_code_modification",
            {
                "db": None,
                "repository_id": 10,
                "modification_request": "Update function",
                "operation": operation,
            },
        )

def test_implicit_preparation_is_rejected():
    with pytest.raises(ToolExecutionError):
        validate_agent_arguments(
            "prepare_code_modification",
            {
                "db": None,
                "repository_id": 10,
                "modification_request": "Update function",
                "file_path": "example.py",
                "proposed_content": "updated",
            },
        )

def test_prepare_requires_complete_arguments():
    with pytest.raises(ToolExecutionError):
        validate_agent_arguments(
            "prepare_code_modification",
            {
                "db": None,
                "repository_id": 10,
                "modification_request": "Update function",
                "operation": "prepare",
            },
        )

def test_explicit_preparation_is_allowed():
    arguments = {
        "db": None,
        "repository_id": 10,
        "modification_request": "Empty example file",
        "operation": "prepare",
        "file_path": "example.py",
        "proposed_content": "",
    }

    assert validate_agent_arguments(
        "prepare_code_modification",
        arguments,
    ) == arguments

def test_repeated_list_search_result_stops():
    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {"query": "Session"},
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
        return_value=[{"path": "sessions.py"}],
    ) as execute:
        result = run_agent_tool(
            db=None,
            repository_id=10,
            user_request="Find Session.",
        )

    execute.assert_called_once()
    assert len(result["steps"]) == 1

def test_invalid_arguments_never_reach_executor():
    selection = {
        "action": "tool_call",
        "tool_name": "search_code",
        "arguments": {
            "query": "Session",
            "limit": -100,
        },
    }

    with patch(
        "app.services.agent_tool_orchestrator.select_tool",
        return_value=selection,
    ), patch(
        "app.services.agent_tool_orchestrator.execute_tool",
    ) as execute:
        with pytest.raises(ToolExecutionError):
            run_agent_tool(
                db=None,
                repository_id=10,
                user_request="Find Session.",
            )

    execute.assert_not_called()