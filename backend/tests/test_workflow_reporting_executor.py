
from unittest.mock import patch

import pytest

from app.services.workflow_reporting_executor import (
    WorkflowReportingExecutor,
)
from tests.test_workflow_lifecycle_service import (
    workflow_context,
)


def test_security_stage_integration(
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

    executor = WorkflowReportingExecutor()

    with patch.object(
        executor.security_service,
        "scan_repository",
        return_value={
            "status": "completed",
            "scanned_files": 2,
            "skipped_files": 0,
            "truncated": False,
            "findings": [],
            "requires_review": False,
        },
    ):

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.tasks[0].status == "completed"
    assert result.status == "running"


def test_security_findings_are_preserved(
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

    executor = WorkflowReportingExecutor()

    with patch.object(
        executor.security_service,
        "scan_repository",
        return_value={
            "status": "completed",
            "scanned_files": 1,
            "skipped_files": 0,
            "truncated": False,
            "findings": [
                {
                    "rule_id": "SEC001",
                    "severity": "high",
                },
            ],
            "requires_review": True,
        },
    ):

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.tasks[0].status == "completed"

    assert result.tasks[0].result[
        "requires_review"
    ] is True

    assert len(
        result.tasks[0].result["findings"]
    ) == 1


@pytest.mark.parametrize(
    "scan_result",
    [
        {
            "status": "partial",
            "scanned_files": 1,
        },
        {
            "status": "completed",
            "scanned_files": 0,
        },
        {
            "status": "completed",
            "scanned_files": 1,
            "truncated": True,
        },
        {
            "status": "completed",
            "scanned_files": 1,
            "skipped_files": 1,
        },
    ],
)
def test_incomplete_security_scan_fails(
    workflow_context,
    scan_result,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    workflow.tasks[0].stage = "security"
    db.commit()

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowReportingExecutor()

    with patch.object(
        executor.security_service,
        "scan_repository",
        return_value=scan_result,
    ):

        result = executor.execute_next_task(
            db, workflow.id, user.id
        )

    assert result.status == "failed"
    assert result.tasks[0].status == "failed"
    assert result.final_report is not None
    assert result.final_report["failed_tasks"] == 1


def test_documentation_stage(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    workflow.tasks[0].stage = "documentation"
    db.commit()

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowReportingExecutor()

    result = executor.execute_next_task(
        db, workflow.id, user.id
    )

    assert result.tasks[0].status == "completed"

    assert result.tasks[0].result[
        "documentation_type"
    ] == "engineering_execution_summary"

    assert result.tasks[0].result[
        "repository_files_modified"
    ] is False


def test_completed_workflow_persists_final_report(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    workflow.tasks[1].stage = "documentation"
    db.commit()

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowReportingExecutor()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 1,
            "files": ["app.py"],
        },
    ):

        result = executor.execute_workflow(
            db, workflow.id, user.id
        )

    assert result.status == "completed"
    assert result.final_report["progress"] == 100
    assert result.final_report["completed_tasks"] == 2

    db.expire_all()

    saved = service.get_workflow(
        db, workflow.id, user.id
    )

    assert saved.final_report["status"] == "completed"


def test_failed_workflow_persists_report(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    executor = WorkflowReportingExecutor()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        side_effect=RuntimeError("Unavailable"),
    ):

        result = executor.execute_workflow(
            db, workflow.id, user.id
        )

    assert result.status == "failed"
    assert result.final_report["failed_tasks"] == 1
    assert result.final_report["progress"] == 0


def test_report_persistence_enforces_ownership(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    executor = WorkflowReportingExecutor()

    with pytest.raises(
        ValueError,
        match="not found",
    ):

        executor.persist_report(
            db, workflow.id, -1
        )


def test_pending_workflow_has_no_final_report(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    executor = WorkflowReportingExecutor()

    result = executor.persist_report(
        db, workflow.id, user.id
    )

    assert result.status == "planned"
    assert result.final_report is None
