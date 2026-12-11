
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.engineering_report_service import (
    EngineeringReportService,
)
from app.services.workflow_security_service import (
    WorkflowSecurityService,
)


def make_task(
    task_id=1,
    stage="testing",
    status="completed",
    result=None,
):

    return SimpleNamespace(
        task_id=task_id,
        title=f"Task {task_id}",
        stage=stage,
        status=status,
        result=result or {},
        attempts=1,
        error_message=None,
    )


def make_workflow(tasks):

    return SimpleNamespace(
        id=1,
        repository_id=2,
        objective="Improve repository",
        requirement="Implement feature",
        status="running",
        tasks=tasks,
    )


def test_report_progress():

    workflow = make_workflow([
        make_task(1),
        make_task(2, status="pending"),
    ])

    report = EngineeringReportService.build_report(
        workflow
    )

    assert report["progress"] == 50
    assert report["completed_tasks"] == 1
    assert report["pending_tasks"] == 1


def test_report_failed_tasks():

    workflow = make_workflow([
        make_task(1, status="failed"),
    ])

    report = EngineeringReportService.build_report(
        workflow
    )

    assert report["failed_tasks"] == 1
    assert report["progress"] == 0


def test_report_empty_workflow():

    report = EngineeringReportService.build_report(
        make_workflow([])
    )

    assert report["total_tasks"] == 0
    assert report["progress"] == 0


def test_report_test_results():

    workflow = make_workflow([
        make_task(
            result={
                "passed": True,
                "exit_code": 0,
                "timed_out": False,
            },
        ),
    ])

    report = EngineeringReportService.build_report(
        workflow
    )

    assert report["test_results"][0]["passed"] is True



def test_report_missing_test_evidence():

    workflow = make_workflow([
        make_task(status="pending"),
    ])

    report = EngineeringReportService.build_report(
        workflow
    )

    assert report["test_results"] == []
    assert report["pending_tasks"] == 1
    assert report["completed_tasks"] == 0


def test_report_security_findings():

    workflow = make_workflow([
        make_task(
            stage="security",
            result={
                "findings": [
                    {"rule_id": "SEC001"},
                    {"rule_id": "SEC002"},
                ],
            },
        ),
    ])

    report = EngineeringReportService.build_report(
        workflow
    )

    assert report["security_finding_count"] == 2


def test_report_modification_ids():

    workflow = make_workflow([
        make_task(
            1,
            stage="implementation",
            result={
                "modification_ids": [2, 1],
            },
        ),
        make_task(
            2,
            stage="debugging",
            result={
                "modification_ids": [2, 3],
            },
        ),
    ])

    report = EngineeringReportService.build_report(
        workflow
    )

    assert report["modification_ids"] == [1, 2, 3]


def test_security_workflow_scan(tmp_path):

    (tmp_path / "app.py").write_text(
        "eval(user_input)",
        encoding="utf-8",
    )

    db = Mock()

    db.get.return_value = SimpleNamespace(
        id=1,
        status="ready",
        workspace_id="a" * 32,
    )

    service = WorkflowSecurityService()

    service.workspace_service = Mock()

    service.workspace_service.get_workspace_path.return_value = (
        tmp_path
    )

    result = service.scan_repository(db, 1)

    assert result["repository_id"] == 1
    assert result["total_findings"] == 1


def test_security_missing_repository():

    db = Mock()
    db.get.return_value = None

    with pytest.raises(
        ValueError,
        match="Repository not found",
    ):

        WorkflowSecurityService().scan_repository(
            db, 1
        )


def test_security_repository_not_ready():

    db = Mock()

    db.get.return_value = SimpleNamespace(
        status="pending",
    )

    with pytest.raises(
        ValueError,
        match="Repository is not ready",
    ):

        WorkflowSecurityService().scan_repository(
            db, 1
        )


@pytest.mark.parametrize(
    "workspace_id",
    [
        None,
        "",
        "../outside",
        "invalid",
    ],
)
def test_security_invalid_workspace(workspace_id):

    db = Mock()

    db.get.return_value = SimpleNamespace(
        status="ready",
        workspace_id=workspace_id,
    )

    with pytest.raises(
        ValueError,
        match="Invalid repository workspace",
    ):

        WorkflowSecurityService().scan_repository(
            db, 1
        )


def test_security_missing_workspace(tmp_path):

    db = Mock()

    db.get.return_value = SimpleNamespace(
        status="ready",
        workspace_id="a" * 32,
    )

    service = WorkflowSecurityService()

    service.workspace_service = Mock()

    service.workspace_service.get_workspace_path.return_value = (
        tmp_path / "missing"
    )

    with pytest.raises(
        ValueError,
        match="Repository workspace not found",
    ):

        service.scan_repository(db, 1)
