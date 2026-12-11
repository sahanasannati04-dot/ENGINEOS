
from app.models.engineering_workflow import utc_now_naive

from app.services.workflow_lifecycle_service import (
    WorkflowLifecycleService,
)

from tests.test_workflow_lifecycle_service import (
    workflow_context,
)

from tests.test_workflow_approval_service import (
    waiting_context,
)

from tests.test_workflow_recovery_chain import (
    mark_applied,
    create_correction,
    reconcile,
)

def test_report_includes_corrective_modifications(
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

    report = result.final_report

    assert report["status"] == "completed"

    assert report["root_modification_ids"] == [
        modification.id
    ]

    assert report["corrective_modification_ids"] == [
        correction.id
    ]

    assert report["effective_modification_ids"] == [
        correction.id
    ]

    assert report["modification_ids"] == sorted([
        modification.id,
        correction.id,
    ])

    assert report["corrective_modification_count"] == 1

    assert report["recovery_in_progress"] is False

    assert len(report["recovery_reports"]) == 1

    assert (
        report["recovery_reports"][0]["validation_passed"]
        is True
    )

def test_report_tracks_pending_corrective_approval(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    correction = create_correction(
        db,
        modification,
        status="prepared",
    )

    result = reconcile(db, user, workflow)

    report = result.final_report

    assert report["status"] == "awaiting_approval"

    assert report["recovery_in_progress"] is True

    assert report["corrective_modification_ids"] == [
        correction.id
    ]

    recovery = report["recovery_reports"][0]

    assert recovery["approval_required"] is True
    assert recovery["validation_passed"] is False
    assert recovery["recovery_attempts"] == 1

def test_retry_clears_outdated_report(
    waiting_context,
):

    db, user, workflow, modification = waiting_context

    mark_applied(modification)
    db.commit()

    result = reconcile(db, user, workflow)

    assert result.status == "failed"
    assert result.final_report is not None

    failed_task = result.tasks[-1]

    result.completed_at = utc_now_naive()
    db.commit()

    lifecycle = WorkflowLifecycleService()

    retried = lifecycle.retry_task(
        db=db,
        workflow_id=result.id,
        user_id=user.id,
        task_id=failed_task.task_id,
    )

    assert retried.status == "approved"
    assert retried.final_report is None
    assert retried.completed_at is None

    assert retried.tasks[-1].status == "pending"
    assert retried.tasks[-1].result is None
    assert retried.tasks[-1].error_message is None

    db.refresh(retried)

    assert retried.final_report is None
    assert retried.completed_at is None