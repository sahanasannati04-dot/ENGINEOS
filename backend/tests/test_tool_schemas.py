
from app.services.tools.tool_schemas import TOOL_SCHEMAS


EXPECTED_TOOLS = {
    "code_search",
    "repository_inspection",
    "file_inspection",
    "symbol_inspection",
    "test_generation",
    "bug_analysis",
    "code_explanation",
    "code_modification",
    "test_execution",
}


def test_all_expected_tools_are_registered_in_schemas():
    assert set(TOOL_SCHEMAS.keys()) == EXPECTED_TOOLS


def test_all_schemas_have_required_metadata():
    for tool_name, schema in TOOL_SCHEMAS.items():
        assert schema["name"] == tool_name
        assert isinstance(schema["description"], str)
        assert schema["description"].strip()

        assert "parameters" in schema
        assert schema["parameters"]["type"] == "object"


def test_all_schemas_have_properties():
    for schema in TOOL_SCHEMAS.values():
        parameters = schema["parameters"]

        assert "properties" in parameters
        assert isinstance(parameters["properties"], dict)
        assert parameters["properties"]


def test_required_parameters_exist_in_properties():
    for schema in TOOL_SCHEMAS.values():
        parameters = schema["parameters"]

        required = parameters.get("required", [])
        properties = parameters["properties"]

        for parameter in required:
            assert parameter in properties


def test_modification_validation_is_not_exposed_to_ai():
    assert "modification_validation" not in TOOL_SCHEMAS


def test_code_modification_schema_only_allows_safe_ai_operations():
    properties = TOOL_SCHEMAS["code_modification"]["parameters"]["properties"]

    assert properties["operation"]["enum"] == ["context", "prepare"]
    assert "original_content" not in properties
    assert "applied_content" not in properties
    assert "modification_id" not in properties
