
from uuid import uuid4
from unittest.mock import patch

import pytest

from fastapi.testclient import TestClient

from app.main import app
from app.db.session import get_db
from app.core.security import create_access_token

from app.models.user import User
from app.models.project import Project
from app.models.repository import Repository
from app.models.conversation import Conversation

@pytest.fixture
def security_context(db_session):
    identifier = uuid4().hex

    owner = User(
        email=f"owner-{identifier}@example.com",
        full_name="Repository Owner",
        hashed_password="unused-test-password",
        is_active=True,
    )

    attacker = User(
        email=f"other-{identifier}@example.com",
        full_name="Other User",
        hashed_password="unused-test-password",
        is_active=True,
    )

    db_session.add_all([owner, attacker])
    db_session.flush()

    project = Project(
        name="Private Owner Project",
        owner_id=owner.id,
    )

    db_session.add(project)
    db_session.flush()

    repository = Repository(
        name="Private Owner Repository",
        url="https://github.com/example/project",
        default_branch="main",
        project_id=project.id,
        status="ready",
    )

    db_session.add(repository)
    db_session.flush()

    conversation = Conversation(
        title="Private Owner Conversation",
        user_id=owner.id,
        repository_id=repository.id,
    )

    db_session.add(conversation)
    db_session.commit()

    def override_db():
        yield db_session

    previous_overrides = dict(
        app.dependency_overrides
    )

    app.dependency_overrides[get_db] = override_db

    owner_headers = {
        "Authorization": (
            "Bearer "
            + create_access_token(str(owner.id))
        )
    }

    attacker_headers = {
        "Authorization": (
            "Bearer "
            + create_access_token(str(attacker.id))
        )
    }

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "owner_headers": owner_headers,
                "attacker_headers": attacker_headers,
                "project_id": project.id,
                "repository_id": repository.id,
                "conversation_id": conversation.id,
                "owner_id": owner.id,
                "attacker_id": attacker.id,
            }

    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(
            previous_overrides
        )

def test_real_jwt_identifies_correct_user(
    security_context,
):
    ctx = security_context

    for headers, expected_id in [
        (
            ctx["owner_headers"],
            ctx["owner_id"],
        ),
        (
            ctx["attacker_headers"],
            ctx["attacker_id"],
        ),
    ]:
        response = ctx["client"].get(
            "/api/v1/auth/me",
            headers=headers,
        )

        assert response.status_code == 200
        assert response.json()["id"] == expected_id

def test_project_list_is_owner_scoped(
    security_context,
):
    ctx = security_context

    owner_response = ctx["client"].get(
        "/api/v1/projects",
        headers=ctx["owner_headers"],
    )

    attacker_response = ctx["client"].get(
        "/api/v1/projects",
        headers=ctx["attacker_headers"],
    )

    assert owner_response.status_code == 200
    assert attacker_response.status_code == 200

    owner_ids = {
        item["id"]
        for item in owner_response.json()
    }

    attacker_ids = {
        item["id"]
        for item in attacker_response.json()
    }

    assert ctx["project_id"] in owner_ids
    assert ctx["project_id"] not in attacker_ids

def test_repository_owner_can_read_repository(
    security_context,
):
    ctx = security_context

    response = ctx["client"].get(
        f"/api/v1/repositories/{ctx['repository_id']}",
        headers=ctx["owner_headers"],
    )

    assert response.status_code == 200
    assert response.json()["id"] == ctx["repository_id"]

def test_other_user_cannot_read_repository(
    security_context,
):
    ctx = security_context

    response = ctx["client"].get(
        f"/api/v1/repositories/{ctx['repository_id']}",
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404

def test_other_user_cannot_create_repository(
    security_context,
):
    ctx = security_context

    with patch(
        "app.api.v1.repositories.enqueue_repository_ingestion"
    ) as enqueue:

        response = ctx["client"].post(
            f"/api/v1/repositories/{ctx['project_id']}",
            headers=ctx["attacker_headers"],
            json={
                "name": "Unauthorized Repository",
                "url": "https://github.com/example/repo",
                "default_branch": "main",
            },
        )

        assert response.status_code == 404
        enqueue.assert_not_called()

def test_other_user_cannot_delete_repository(
    security_context,
):
    ctx = security_context

    response = ctx["client"].delete(
        f"/api/v1/repositories/{ctx['repository_id']}",
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404

    owner_response = ctx["client"].get(
        f"/api/v1/repositories/{ctx['repository_id']}",
        headers=ctx["owner_headers"],
    )

    assert owner_response.status_code == 200

def test_owner_can_read_conversation(
    security_context,
):
    ctx = security_context

    response = ctx["client"].get(
        f"/api/v1/conversations/{ctx['conversation_id']}",
        headers=ctx["owner_headers"],
    )

    assert response.status_code == 200
    assert response.json()["id"] == ctx["conversation_id"]

def test_other_user_cannot_read_conversation(
    security_context,
):
    ctx = security_context

    response = ctx["client"].get(
        f"/api/v1/conversations/{ctx['conversation_id']}",
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404

def test_other_user_cannot_add_conversation_message(
    security_context,
):
    ctx = security_context

    response = ctx["client"].post(
        (
            "/api/v1/conversations/"
            f"{ctx['conversation_id']}/messages"
        ),
        headers=ctx["attacker_headers"],
        params={
            "role": "user",
            "content": "Unauthorized message",
        },
    )

    assert response.status_code == 404

    owner_response = ctx["client"].get(
        f"/api/v1/conversations/{ctx['conversation_id']}",
        headers=ctx["owner_headers"],
    )

    assert owner_response.status_code == 200
    assert owner_response.json()["messages"] == []

def test_other_user_cannot_create_repository_conversation(
    security_context,
):
    ctx = security_context

    response = ctx["client"].post(
        "/api/v1/conversations",
        headers=ctx["attacker_headers"],
        json={
            "repository_id": ctx["repository_id"],
            "title": "Unauthorized Conversation",
        },
    )

    assert response.status_code == 404

def test_other_user_cannot_list_repository_conversations(
    security_context,
):
    ctx = security_context

    response = ctx["client"].get(
        (
            "/api/v1/conversations/repository/"
            f"{ctx['repository_id']}"
        ),
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404

def test_other_user_cannot_access_agent(
    security_context,
):
    ctx = security_context

    response = ctx["client"].post(
        (
            "/api/v1/agent-questions/"
            f"{ctx['project_id']}/"
            f"{ctx['repository_id']}"
        ),
        headers=ctx["attacker_headers"],
        json={
            "question": "Explain the repository code."
        },
    )

    assert response.status_code == 404

def test_unauthenticated_user_cannot_read_repository(
    security_context,
):
    ctx = security_context

    response = ctx["client"].get(
        f"/api/v1/repositories/{ctx['repository_id']}"
    )

    assert response.status_code == 401



from app.models.code_modification import CodeModification

from app.models.engineering_workflow import (
    EngineeringWorkflow,
    EngineeringWorkflowTask,
)

@pytest.fixture
def extended_security_context(
    security_context,
    db_session,
):
    ctx = security_context

    modification = CodeModification(
        repository_id=ctx["repository_id"],
        file_path="example.py",
        original_content="value = 1\n",
        proposed_content="value = 2\n",
        diff="-value = 1\n+value = 2\n",
        status="prepared",
        approval_required=True,
    )

    workflow = EngineeringWorkflow(
        repository_id=ctx["repository_id"],
        requirement="Improve example code",
        objective="Improve maintainability",
        status="planned",
        plan={
            "objective": "Improve maintainability",
            "tasks": [],
        },
    )

    db_session.add_all([
        modification,
        workflow,
    ])

    db_session.flush()

    task = EngineeringWorkflowTask(
        workflow_id=workflow.id,
        task_id=1,
        position=1,
        title="Inspect repository",
        description="Inspect example code",
        stage="analysis",
        status="pending",
        dependencies=[],
        acceptance_criteria=[],
    )

    db_session.add(task)
    db_session.commit()

    ctx.update({
        "modification_id": modification.id,
        "workflow_id": workflow.id,
        "task_id": task.task_id,
        "task_database_id": task.id,
    })

    return ctx

def test_other_user_cannot_ask_repository_question(
    extended_security_context,
):
    ctx = extended_security_context

    response = ctx["client"].post(
        (
            "/api/v1/repository-questions/"
            f"{ctx['project_id']}/"
            f"{ctx['repository_id']}"
        ),
        headers=ctx["attacker_headers"],
        json={
            "question": "Explain the repository."
        },
    )

    assert response.status_code == 404

@pytest.mark.parametrize(
    "method,suffix",
    [
        ("GET", ""),
        ("GET", "/{modification_id}"),
        ("POST", "/{modification_id}/approve"),
        ("POST", "/{modification_id}/reject"),
        ("POST", "/{modification_id}/rollback"),
        ("POST", "/{modification_id}/resolve-recovery"),
    ],
)
def test_other_user_cannot_access_modifications(
    extended_security_context,
    db_session,
    method,
    suffix,
):
    ctx = extended_security_context

    path = (
        "/api/v1/agent-questions/"
        f"{ctx['project_id']}/"
        f"{ctx['repository_id']}/modifications"
        + suffix.format(**ctx)
    )

    response = ctx["client"].request(
        method,
        path,
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404

    db_session.expire_all()

    modification = db_session.get(
        CodeModification,
        ctx["modification_id"],
    )

    assert modification is not None
    assert modification.status == "prepared"
    assert modification.approval_required is True
    assert modification.approved_at is None
    assert modification.applied_at is None
    assert modification.rolled_back_at is None

@pytest.mark.parametrize(
    "method",
    ["GET", "POST"],
)
def test_other_user_cannot_access_repository_workflows(
    extended_security_context,
    method,
):
    ctx = extended_security_context

    path = (
        "/api/v1/engineering-workflows/repository/"
        f"{ctx['repository_id']}"
    )

    kwargs = {}

    if method == "POST":
        kwargs["json"] = {
            "requirement": "Improve repository code"
        }

    response = ctx["client"].request(
        method,
        path,
        headers=ctx["attacker_headers"],
        **kwargs,
    )

    assert response.status_code == 404

@pytest.mark.parametrize(
    "method,suffix",
    [
        ("GET", ""),
        ("POST", "/approve"),
        ("POST", "/execute-next"),
        ("POST", "/execute"),
        ("POST", "/reconcile"),
        ("POST", "/resume"),
        ("POST", "/tasks/{task_id}/retry"),
    ],
)
def test_other_user_cannot_access_workflow_operations(
    extended_security_context,
    db_session,
    method,
    suffix,
):
    ctx = extended_security_context

    path = (
        "/api/v1/engineering-workflows/"
        f"{ctx['workflow_id']}"
        + suffix.format(**ctx)
    )

    response = ctx["client"].request(
        method,
        path,
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404

    db_session.expire_all()

    workflow = db_session.get(
        EngineeringWorkflow,
        ctx["workflow_id"],
    )

    task = db_session.get(
        EngineeringWorkflowTask,
        ctx["task_database_id"],
    )

    assert workflow is not None
    assert workflow.status == "planned"
    assert workflow.completed_at is None

    assert task is not None
    assert task.status == "pending"
    assert task.attempts == 0

def test_other_user_cannot_verify_repository_workspace(
    extended_security_context,
):
    ctx = extended_security_context

    response = ctx["client"].get(
        (
            "/api/v1/repositories/"
            f"{ctx['repository_id']}/verify"
        ),
        headers=ctx["attacker_headers"],
    )

    assert response.status_code == 404
