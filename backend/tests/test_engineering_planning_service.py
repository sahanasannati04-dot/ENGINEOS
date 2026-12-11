
import json
from unittest.mock import Mock

import pytest

from app.services.engineering_planning_service import (
    EngineeringPlanningService,
)


@pytest.fixture
def planning_context():

    plan = {
        "objective": "Implement booking validation",
        "summary": "Prevent conflicting bookings",
        "functional_requirements": [
            "Detect conflicting bookings"
        ],
        "non_functional_requirements": [
            "Preserve existing functionality"
        ],
        "assumptions": [],
        "constraints": ["Human approval required"],
        "risks": ["Incorrect conflict detection"],
        "acceptance_criteria": [
            "Conflicting bookings are rejected"
        ],
        "tasks": [
            {
                "task_id": 1,
                "title": "Inspect booking service",
                "description": "Find booking validation logic",
                "stage": "repository_analysis",
                "dependencies": [],
                "acceptance_criteria": [
                    "Relevant logic identified"
                ],
            },
            {
                "task_id": 2,
                "title": "Implement validation",
                "description": "Prepare corrective changes",
                "stage": "implementation",
                "dependencies": [1],
                "acceptance_criteria": [
                    "Validation proposal prepared"
                ],
            },
        ],
    }

    provider = Mock()
    provider.generate.return_value = json.dumps(plan)

    service = EngineeringPlanningService(
        provider=provider,
    )

    return service, provider, plan


def test_create_engineering_plan(planning_context):

    service, provider, plan = planning_context

    result = service.create_plan(
        "Implement booking validation"
    )

    assert result["status"] == "planned"
    assert result["approval_required"] is True
    assert len(result["tasks"]) == 2
    assert result["tasks"][0]["status"] == "pending"

    provider.generate.assert_called_once()


def test_empty_requirement(planning_context):

    service, provider, plan = planning_context

    with pytest.raises(ValueError, match="empty"):
        service.create_plan(" ")

    provider.generate.assert_not_called()


def test_requirement_size_limit(planning_context):

    service, provider, plan = planning_context

    with pytest.raises(ValueError, match="size limit"):
        service.create_plan("a" * 12001)

    provider.generate.assert_not_called()


def test_invalid_json(planning_context):

    service, provider, plan = planning_context

    provider.generate.return_value = "invalid JSON"

    with pytest.raises(ValueError, match="valid JSON"):
        service.create_plan("Implement feature")


def test_duplicate_task_id(planning_context):

    service, provider, plan = planning_context

    plan["tasks"][1]["task_id"] = 1

    provider.generate.return_value = json.dumps(plan)

    with pytest.raises(ValueError, match="Duplicate"):
        service.create_plan("Implement feature")


def test_invalid_dependency(planning_context):

    service, provider, plan = planning_context

    plan["tasks"][1]["dependencies"] = [99]

    provider.generate.return_value = json.dumps(plan)

    with pytest.raises(ValueError, match="dependency"):
        service.create_plan("Implement feature")


def test_circular_dependency(planning_context):

    service, provider, plan = planning_context

    plan["tasks"][0]["dependencies"] = [2]

    provider.generate.return_value = json.dumps(plan)

    with pytest.raises(ValueError, match="dependency"):
        service.create_plan("Implement feature")


def test_repository_context_is_included(planning_context):

    service, provider, plan = planning_context

    service.create_plan(
        requirement="Implement feature",
        repository_context="Existing booking service",
    )

    prompt = provider.generate.call_args.kwargs["prompt"]

    assert "Existing booking service" in prompt
    assert "Implement feature" in prompt


def test_fenced_json(planning_context):

    service, provider, plan = planning_context

    provider.generate.return_value = (
        "```json\n" + json.dumps(plan) + "\n```"
    )

    result = service.create_plan("Implement feature")

    assert result["status"] == "planned"


def test_invalid_task_stage(planning_context):

    service, provider, plan = planning_context

    plan["tasks"][0]["stage"] = "automatic_approval"

    provider.generate.return_value = json.dumps(plan)

    with pytest.raises(ValueError):
        service.create_plan("Implement feature")
