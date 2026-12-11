
import pytest

from app.models.code_modification import CodeModification
from app.models.engineering_workflow import utc_now_naive

from app.services.workflow_approval_service import (
    WorkflowApprovalService,
)

from tests.test_workflow_lifecycle_service import (
    workflow_context,
)
from tests.test_workflow_approval_service import (
    waiting_context,
)

def mark_applied(modification, status="validation_failed"):

    modification.status = status
    modification.approved_at = utc_now_naive()
    modification.applied_at = utc_now_naive()
    modification.applied_content = (
        modification.proposed_content
    )

def create_correction(
    db,
    parent,
    status="prepared",
    proposed_content="value = 3\n",
):

    correction = CodeModification(
        repository_id=parent.repository_id,
        parent_modification_id=parent.id,
        recovery_attempt=parent.recovery_attempt + 1,
        file_path=parent.file_path,
        original_content=parent.applied_content,
        proposed_content=proposed_content,
        diff="-old\n+corrected\n",
        status="prepared",
        approval_required=True,
        is_new_file=False,
    )

    if status in (
        "applied",
        "validated",
        "validation_failed",
    ):
        mark_applied(correction, status)

    db.add(correction)
    db.commit()
    db.refresh(correction)

    return correction

def reconcile(db, user, workflow):

    return WorkflowApprovalService().reconcile_approval(
        db=db,
        workflow_id=workflow.id,
        user_id=user.id,
    )

def test_prepared_correction_waits_for_approval(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(db, modification)

    result = reconcile(db, user, workflow)

    task = result.tasks[-1]

    assert result.status == "awaiting_approval"
    assert task.status == "awaiting_approval"
    assert task.result["approval_required"] is True
    assert task.result["validation_passed"] is False
    assert task.result["recovery_in_progress"] is True

    assert task.result["effective_modification_ids"] == [
        correction.id
    ]

    assert task.result["modification_ids"] == [
        modification.id
    ]

def test_applied_correction_waits_for_validation(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    create_correction(
        db,
        modification,
        status="applied",
    )

    result = reconcile(db, user, workflow)

    task = result.tasks[-1]

    assert result.status == "awaiting_approval"
    assert task.result["approval_required"] is False
    assert task.result["validation_passed"] is False

def test_validated_correction_completes_workflow(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(
        db,
        modification,
        status="validated",
    )

    result = reconcile(db, user, workflow)

    task = result.tasks[-1]

    assert result.status == "completed"
    assert task.status == "completed"
    assert task.result["validation_passed"] is True
    assert task.result["recovery_in_progress"] is False

    assert task.result["effective_modification_ids"] == [
        correction.id
    ]

    assert result.final_report is not None
    assert result.final_report["status"] == "completed"

def test_second_correction_can_complete_workflow(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    first = create_correction(
        db,
        modification,
        status="validation_failed",
    )

    second = create_correction(
        db,
        first,
        status="validated",
        proposed_content="value = 4\n",
    )

    result = reconcile(db, user, workflow)

    task = result.tasks[-1]

    assert result.status == "completed"
    assert task.result["recovery_attempts"] == 2

    assert task.result["effective_modification_ids"] == [
        second.id
    ]

    chain = task.result["recovery_chains"][
        str(modification.id)
    ]

    assert [
        item["modification_id"]
        for item in chain
    ] == [
        modification.id,
        first.id,
        second.id,
    ]

def test_recovery_limit_exhaustion_fails_workflow(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    first = create_correction(
        db,
        modification,
        status="validation_failed",
    )

    create_correction(
        db,
        first,
        status="validation_failed",
        proposed_content="value = 4\n",
    )

    result = reconcile(db, user, workflow)

    task = result.tasks[-1]

    assert result.status == "failed"
    assert task.status == "failed"
    assert task.result["recovery_limit_reached"] is True
    assert task.result["validation_passed"] is False
    assert task.result["approval_required"] is False

def test_invalid_correction_file_is_rejected(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(db, modification)

    correction.file_path = "unrelated.py"
    db.commit()

    with pytest.raises(
        ValueError,
        match="Invalid corrective modification linkage",
    ):
        reconcile(db, user, workflow)

def test_invalid_correction_content_is_rejected(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(db, modification)

    correction.original_content = "unrelated content"
    db.commit()

    with pytest.raises(
        ValueError,
        match="Invalid corrective modification linkage",
    ):
        reconcile(db, user, workflow)

def test_correction_without_approval_cannot_complete(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(
        db,
        modification,
        status="validated",
    )

    correction.approved_at = None
    db.commit()

    result = reconcile(db, user, workflow)

    assert result.status == "awaiting_approval"

    assert (
        result.tasks[-1].result["validation_passed"]
        is False
    )

def test_rolled_back_correction_fails_workflow(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(
        db,
        modification,
        status="applied",
    )

    correction.status = "rolled_back"
    correction.rolled_back_at = utc_now_naive()
    db.commit()

    result = reconcile(db, user, workflow)

    assert result.status == "failed"

    assert (
        result.tasks[-1].result["validation_passed"]
        is False
    )