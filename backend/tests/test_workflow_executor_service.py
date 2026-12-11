
from unittest.mock import patch

import pytest

from app.models.code_modification import CodeModification

from app.services.workflow_executor_service import (
    WorkflowExecutorService,
)

from tests.test_workflow_lifecycle_service import (
    workflow_context,
)


def test_executor_requires_workflow_approval(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    executor = WorkflowExecutorService()

    with pytest.raises(
        ValueError,
        match="must be approved",
    ):

        executor.execute_next_task(
            db,
            workflow.id,
            user.id,
        )


def test_executor_enforces_ownership(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    executor = WorkflowExecutorService()

    with pytest.raises(
        ValueError,
        match="not found",
    ):

        executor.execute_next_task(
            db,
            workflow.id,
            -1,
        )


def test_executor_completes_repository_analysis(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowExecutorService()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 2,
            "files": ["app.py", "test_app.py"],
        },
    ):

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.tasks[0].status == "completed"
    assert result.tasks[1].status == "pending"
    assert result.status == "running"


def test_executor_rejects_empty_repository(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowExecutorService()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 0,
            "files": [],
        },
    ):

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.status == "failed"
    assert result.tasks[0].status == "failed"
    assert result.tasks[1].status == "pending"


def test_executor_pauses_for_code_approval(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    repository_id = workflow.repository_id

    def fake_agent(**kwargs):

        modification = CodeModification(
            repository_id=repository_id,
            file_path="app.py",
            original_content="value = 1",
            proposed_content="value = 2",
            diff="-value = 1\n+value = 2",
            status="prepared",
            approval_required=True,
            is_new_file=False,
        )

        db.add(modification)
        db.commit()
        db.refresh(modification)

        return {
            "action": "tool_call",
            "steps": [
                {
                    "tool_name": (
                        "prepare_code_modification"
                    ),
                    "result": {
                        "modification_id": (
                            modification.id
                        ),
                    },
                },
            ],
        }

    executor = WorkflowExecutorService()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 1,
            "files": ["app.py"],
        },
    ), patch(
        "app.services.workflow_executor_service.run_agent_tool",
        side_effect=fake_agent,
    ) as agent:

        result = executor.execute_workflow(
            db, workflow.id, user.id
        )

        assert result.status == "awaiting_approval"

        assert result.tasks[0].status == "completed"

        assert result.tasks[1].status == (
            "awaiting_approval"
        )

        ids = result.tasks[1].result[
            "modification_ids"
        ]

        assert len(ids) == 1

        modification = db.get(
            CodeModification,
            ids[0],
        )

        assert modification.status == "prepared"
        assert modification.approval_required is True

        executor.execute_workflow(
            db, workflow.id, user.id
        )

        agent.assert_called_once()


def test_executor_rejects_unpersisted_proposal(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowExecutorService()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 1,
            "files": ["app.py"],
        },
    ), patch(
        "app.services.workflow_executor_service.run_agent_tool",
        return_value={
            "action": "tool_call",
            "steps": [
                {
                    "tool_name": (
                        "prepare_code_modification"
                    ),
                    "result": {
                        "modification_id": -999,
                    },
                },
            ],
        },
    ):

        result = executor.execute_workflow(
            db, workflow.id, user.id
        )

    assert result.status == "failed"
    assert result.tasks[1].status == "failed"


def test_executor_handles_tool_failure(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowExecutorService()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        side_effect=RuntimeError("Tool unavailable"),
    ):

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.status == "failed"
    assert result.tasks[0].status == "failed"

    assert result.tasks[0].error_message == (
        "Engineering task execution failed."
    )


@pytest.mark.parametrize(
    "passed,exit_code,timed_out,expected",
    [
        (True, 0, False, "completed"),
        (False, 1, False, "failed"),
        (False, 124, True, "failed"),
        (True, 0, True, "failed"),
    ],
)
def test_executor_testing_stage(
    workflow_context,
    passed,
    exit_code,
    timed_out,
    expected,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    workflow.tasks[0].stage = "testing"
    db.commit()

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowExecutorService()

    with patch(
        "app.services.workflow_executor_service.prepare_test_execution",
        return_value={
            "passed": passed,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "stdout": "",
            "stderr": "",
        },
    ) as test_execution:

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.tasks[0].status == expected

    test_execution.assert_called_once_with(
        db=db,
        repository_id=workflow.repository_id,
    )


def test_executor_does_not_fake_unsupported_stage(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    workflow.tasks[0].stage = "security"
    db.commit()

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowExecutorService()

    result = executor.execute_next_task(
        db, workflow.id, user.id
    )

    assert result.status == "failed"
    assert result.tasks[0].status == "failed"

    assert "not configured" in (
        result.tasks[0].error_message
    )
