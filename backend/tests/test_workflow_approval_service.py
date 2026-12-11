
import pytest

from app.models.code_modification import (
    CodeModification,
)
from app.models.engineering_workflow import (
    utc_now_naive,
)
from app.services.workflow_approval_service import (
    WorkflowApprovalService,
)
from tests.test_workflow_lifecycle_service import (
    workflow_context,
)


@pytest.fixture
def waiting_context(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    lifecycle.start_task(
        db, workflow.id, user.id, 1
    )

    lifecycle.finish_task(
        db,
        workflow.id,
        user.id,
        1,
        result={"inspection": "complete"},
        outcome="completed",
    )

    lifecycle.start_task(
        db, workflow.id, user.id, 2
    )

    modification = CodeModification(
        repository_id=workflow.repository_id,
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

    lifecycle.finish_task(
        db,
        workflow.id,
        user.id,
        2,
        result={
            "modification_ids": [
                modification.id
            ],
            "approval_required": True,
        },
        outcome="awaiting_approval",
    )

    return db, user, workflow, modification


def test_prepared_modification_keeps_workflow_paused(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    result = (
        WorkflowApprovalService()
        .reconcile_approval(
            db, workflow.id, user.id
        )
    )

    assert result.status == "awaiting_approval"

    assert result.tasks[1].status == (
        "awaiting_approval"
    )


def test_applied_but_unvalidated_modification(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    modification.status = "applied"
    modification.approved_at = utc_now_naive()
    modification.applied_at = utc_now_naive()

    modification.applied_content = (
        modification.proposed_content
    )

    db.commit()

    result = (
        WorkflowApprovalService()
        .reconcile_approval(
            db, workflow.id, user.id
        )
    )

    assert result.status == "awaiting_approval"


def test_validated_modification_completes_workflow(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    modification.status = "validated"
    modification.approved_at = utc_now_naive()
    modification.applied_at = utc_now_naive()

    modification.applied_content = (
        modification.proposed_content
    )

    db.commit()

    result = (
        WorkflowApprovalService()
        .reconcile_approval(
            db, workflow.id, user.id
        )
    )

    assert result.status == "completed"
    assert result.tasks[1].status == "completed"
    assert result.completed_at is not None

    assert result.tasks[1].result[
        "validation_passed"
    ] is True


@pytest.mark.parametrize(
    "modification_status",
    [
        "validation_failed",
        "rolled_back",
    ],
)
def test_failed_modification_fails_workflow(
    waiting_context,
    modification_status,
):

    db, user, workflow, modification = (
        waiting_context
    )

    modification.status = modification_status
    db.commit()

    result = (
        WorkflowApprovalService()
        .reconcile_approval(
            db, workflow.id, user.id
        )
    )

    assert result.status == "failed"
    assert result.tasks[1].status == "failed"
    assert result.tasks[1].error_message


def test_approval_reconciliation_enforces_ownership(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    with pytest.raises(
        ValueError,
        match="not found",
    ):

        WorkflowApprovalService().reconcile_approval(
            db, workflow.id, -1
        )


def test_missing_modification_is_rejected(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    workflow.tasks[1].result = {
        "modification_ids": [999999999],
    }

    db.commit()

    with pytest.raises(
        ValueError,
        match="modification not found",
    ):

        WorkflowApprovalService().reconcile_approval(
            db, workflow.id, user.id
        )


def test_nonwaiting_workflow_is_rejected(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    with pytest.raises(
        ValueError,
        match="not awaiting approval",
    ):

        WorkflowApprovalService().reconcile_approval(
            db, workflow.id, user.id
        )


def test_validation_without_approval_is_insufficient(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    modification.status = "validated"
    db.commit()

    result = (
        WorkflowApprovalService()
        .reconcile_approval(
            db, workflow.id, user.id
        )
    )

    assert result.status == "awaiting_approval"


def test_invalid_modification_ids_are_rejected(
    waiting_context,
):

    db, user, workflow, modification = (
        waiting_context
    )

    workflow.tasks[1].result = {
        "modification_ids": [],
    }

    db.commit()

    with pytest.raises(
        ValueError,
        match="Invalid modification references",
    ):

        WorkflowApprovalService().reconcile_approval(
            db, workflow.id, user.id
        )
