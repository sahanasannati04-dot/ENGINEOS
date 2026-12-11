
from unittest.mock import Mock

import pytest

from app.models.user import User
from app.models.project import Project
from app.models.repository import Repository

from app.services.engineering_workflow_service import (
    EngineeringWorkflowService,
)
from app.services.workflow_lifecycle_service import (
    WorkflowLifecycleService,
)


@pytest.fixture
def workflow_context(db_session):

    user = User(
        email="workflow@test.local",
        full_name="Workflow Test User",
        hashed_password="test-hash",
    )

    db_session.add(user)
    db_session.flush()

    project = Project(
        name="Workflow Test Project",
        owner_id=user.id,
    )

    db_session.add(project)
    db_session.flush()

    repository = Repository(
        name="Workflow Test Repository",
        url="https://github.com/example/workflow.git",
        default_branch="main",
        language="Python",
        status="ready",
        project_id=project.id,
    )

    db_session.add(repository)
    db_session.commit()

    planner = Mock()

    planner.create_plan.return_value = {
        "objective": "Implement feature",
        "status": "planned",
        "approval_required": True,
        "tasks": [
            {
                "task_id": 1,
                "title": "Inspect repository",
                "description": "Inspect existing code",
                "stage": "repository_analysis",
                "dependencies": [],
                "acceptance_criteria": [
                    "Relevant code identified"
                ],
            },
            {
                "task_id": 2,
                "title": "Implement feature",
                "description": "Prepare implementation",
                "stage": "implementation",
                "dependencies": [1],
                "acceptance_criteria": [
                    "Implementation prepared"
                ],
            },
        ],
    }

    service = EngineeringWorkflowService(
        planning_service=planner
    )

    workflow = service.create_workflow(
        db=db_session,
        repository_id=repository.id,
        user_id=user.id,
        requirement="Implement feature",
    )

    return (
        db_session,
        user,
        workflow,
        service,
        WorkflowLifecycleService(),
    )


def test_workflow_persistence(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    db.expire_all()

    saved = service.get_workflow(
        db, workflow.id, user.id
    )

    assert saved.status == "planned"
    assert len(saved.tasks) == 2
    assert saved.tasks[1].dependencies == [1]

    data = service.serialize_workflow(saved)

    assert data["progress"] == 0
    assert data["total_tasks"] == 2


def test_workflow_ownership(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    with pytest.raises(ValueError, match="not found"):
        service.get_workflow(
            db, workflow.id, -1
        )

    with pytest.raises(ValueError, match="not found"):
        lifecycle.approve_workflow(
            db, workflow.id, -1
        )


def test_approval_required(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    with pytest.raises(ValueError, match="not ready"):
        lifecycle.start_task(
            db, workflow.id, user.id, 1
        )


def test_approve_workflow(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    approved = lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    assert approved.status == "approved"

    ready = lifecycle.get_ready_tasks(approved)

    assert [task.task_id for task in ready] == [1]


def test_dependency_enforcement(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    with pytest.raises(ValueError, match="not ready"):
        lifecycle.start_task(
            db, workflow.id, user.id, 2
        )


def test_workflow_completion(workflow_context):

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

    finished = lifecycle.finish_task(
        db,
        workflow.id,
        user.id,
        2,
        result={"test_fixture": "complete"},
        outcome="completed",
    )

    assert finished.status == "completed"
    assert finished.completed_at is not None

    data = service.serialize_workflow(finished)

    assert data["progress"] == 100
    assert data["completed_tasks"] == 2


def test_failure_and_retry(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    lifecycle.start_task(
        db, workflow.id, user.id, 1
    )

    failed = lifecycle.finish_task(
        db,
        workflow.id,
        user.id,
        1,
        result={},
        outcome="failed",
        error_message="Execution failed",
    )

    assert failed.status == "failed"

    retried = lifecycle.retry_task(
        db, workflow.id, user.id, 1
    )

    assert retried.status == "approved"
    assert retried.tasks[0].status == "pending"

    task = lifecycle.start_task(
        db, workflow.id, user.id, 1
    )

    assert task.attempts == 2


def test_awaiting_approval_blocks_execution(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    lifecycle.start_task(
        db, workflow.id, user.id, 1
    )

    waiting = lifecycle.finish_task(
        db,
        workflow.id,
        user.id,
        1,
        result={"modification_id": 123},
        outcome="awaiting_approval",
    )

    assert waiting.status == "awaiting_approval"
    assert lifecycle.get_ready_tasks(waiting) == []


def test_duplicate_task_execution_blocked(
    workflow_context,
):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    lifecycle.start_task(
        db, workflow.id, user.id, 1
    )

    with pytest.raises(ValueError, match="not ready"):
        lifecycle.start_task(
            db, workflow.id, user.id, 1
        )


def test_retry_limit(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    for attempt in range(3):

        lifecycle.start_task(
            db, workflow.id, user.id, 1
        )

        lifecycle.finish_task(
            db,
            workflow.id,
            user.id,
            1,
            result={},
            outcome="failed",
        )

        if attempt < 2:
            lifecycle.retry_task(
                db, workflow.id, user.id, 1
            )

    with pytest.raises(ValueError, match="attempt limit"):
        lifecycle.retry_task(
            db, workflow.id, user.id, 1
        )
