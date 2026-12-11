
from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.core.dependencies import get_current_user
from app.db.session import get_db

from tests.test_workflow_lifecycle_service import (
    workflow_context,
)
from tests.test_workflow_approval_service import (
    waiting_context,
)


BASE_URL = "/api/v1/engineering-workflows"


@pytest.fixture
def client_context(workflow_context):

    db, user, workflow, service, lifecycle = (
        workflow_context
    )

    previous_overrides = dict(
        app.dependency_overrides
    )

    app.dependency_overrides[get_db] = lambda: db

    app.dependency_overrides[
        get_current_user
    ] = lambda: user

    try:

        with TestClient(app) as client:

            yield (
                client,
                db,
                user,
                workflow,
                lifecycle,
            )

    finally:

        app.dependency_overrides.clear()

        app.dependency_overrides.update(
            previous_overrides
        )


def test_get_workflow(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.get(
        f"{BASE_URL}/{workflow.id}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "planned"


def test_list_repository_workflows(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.get(
        f"{BASE_URL}/repository/"
        f"{workflow.repository_id}"
    )

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_approve_workflow_api(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.post(
        f"{BASE_URL}/{workflow.id}/approve"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_duplicate_approval_rejected(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    response = client.post(
        f"{BASE_URL}/{workflow.id}/approve"
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "endpoint",
    ["execute", "execute-next"],
)
def test_execution_requires_approval(
    client_context,
    endpoint,
):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.post(
        f"{BASE_URL}/{workflow.id}/{endpoint}"
    )

    assert response.status_code == 409


def test_execute_next_task_api(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 1,
            "files": ["app.py"],
        },
    ):

        response = client.post(
            f"{BASE_URL}/{workflow.id}/execute-next"
        )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "running"
    assert data["completed_tasks"] == 1
    assert data["progress"] == 50


def test_execute_workflow_api(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    lifecycle.approve_workflow(
        db, workflow.id, user.id
    )

    workflow.tasks[1].stage = "testing"
    db.commit()

    with patch(
        "app.services.workflow_executor_service.inspect_repository",
        return_value={
            "exists": True,
            "file_count": 1,
            "files": ["app.py"],
        },
    ), patch(
        "app.services.workflow_executor_service.prepare_test_execution",
        return_value={
            "passed": True,
            "exit_code": 0,
            "timed_out": False,
            "stdout": "2 passed",
            "stderr": "",
        },
    ):

        response = client.post(
            f"{BASE_URL}/{workflow.id}/execute"
        )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["progress"] == 100


def test_reconcile_nonwaiting_workflow(
    client_context,
):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.post(
        f"{BASE_URL}/{workflow.id}/reconcile"
    )

    assert response.status_code == 409


def test_retry_failed_task_api(client_context):

    client, db, user, workflow, lifecycle = (
        client_context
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
        result={},
        outcome="failed",
        error_message="Execution failed",
    )

    response = client.post(
        f"{BASE_URL}/{workflow.id}/tasks/1/retry"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"

    assert response.json()["tasks"][0]["status"] == (
        "pending"
    )


@pytest.mark.parametrize(
    "endpoint",
    [
        "approve",
        "execute",
        "execute-next",
        "reconcile",
        "resume",
        "tasks/1/retry",
    ],
)
def test_missing_workflow_api(
    client_context,
    endpoint,
):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.post(
        f"{BASE_URL}/999999999/{endpoint}"
    )

    assert response.status_code == 404


def test_resume_does_not_bypass_plan_approval(
    client_context,
):

    client, db, user, workflow, lifecycle = (
        client_context
    )

    response = client.post(
        f"{BASE_URL}/{workflow.id}/resume"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "planned"
    assert response.json()["progress"] == 0


def test_workflow_api_enforces_ownership(
    client_context,
):

    from types import SimpleNamespace

    client, db, user, workflow, lifecycle = (
        client_context
    )

    app.dependency_overrides[
        get_current_user
    ] = lambda: SimpleNamespace(id=-1)

    response = client.post(
        f"{BASE_URL}/{workflow.id}/approve"
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "endpoint",
    ["reconcile", "resume"],
)
def test_pending_code_approval_stays_paused(
    waiting_context,
    endpoint,
):

    db, user, workflow, modification = (
        waiting_context
    )

    previous_overrides = dict(
        app.dependency_overrides
    )

    app.dependency_overrides[get_db] = lambda: db

    app.dependency_overrides[
        get_current_user
    ] = lambda: user

    try:

        with TestClient(app) as client:

            response = client.post(
                f"{BASE_URL}/{workflow.id}/{endpoint}"
            )

        assert response.status_code == 200

        assert response.json()["status"] == (
            "awaiting_approval"
        )

        db.refresh(modification)

        assert modification.status == "prepared"

    finally:

        app.dependency_overrides.clear()

        app.dependency_overrides.update(
            previous_overrides
        )
