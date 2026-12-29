
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.main import app
from app.models.code_modification import CodeModification
from app.models.project import Project
from app.models.repository import Repository
from app.models.user import User

from app.services.tools.code_modification_tool import (
    prepare_code_modification,
)


MODULE = "app.api.v1.agent_questions"


@pytest.fixture
def concurrency_context(test_engine, tmp_path):

    target = tmp_path / "app.py"

    target.write_text(
        "value = 1\n",
        encoding="utf-8",
    )

    user_id = None

    try:

        with Session(test_engine) as db:

            user = User(
                email=f"concurrency-{uuid4().hex}@test.local",
                full_name="Concurrency Test User",
                hashed_password="test-password-hash",
            )

            db.add(user)
            db.flush()

            user_id = user.id

            project = Project(
                name="Concurrency Test Project",
                description="Concurrent API integration testing.",
                owner_id=user.id,
            )

            db.add(project)
            db.flush()

            repository = Repository(
                name="Concurrency Test Repository",
                url="https://github.com/example/test.git",
                default_branch="main",
                language="Python",
                status="ready",
                workspace_id=uuid4().hex,
                project_id=project.id,
            )

            db.add(repository)
            db.flush()

            project_id = project.id
            repository_id = repository.id

            with patch(
                "app.services.tools.code_modification_tool."
                "_get_repository_workspace_path",
                return_value=str(tmp_path),
            ):

                result = prepare_code_modification(
                    db=db,
                    repository_id=repository_id,
                    modification_request="Update value.",
                    file_path="app.py",
                    proposed_content="value = 2\n",
                )

            modification_id = result["modification_id"]

        def override_db():

            with Session(test_engine) as db:

                db.execute(
                    text("SET LOCAL lock_timeout = '10s'")
                )

                yield db

        def override_user():

            return SimpleNamespace(
                id=user_id,
                is_active=True,
            )

        def validate_modification(
            db,
            repository_id,
            modification_id,
            **kwargs,
        ):

            modification = db.scalar(
                select(CodeModification)
                .where(
                    CodeModification.id == modification_id,
                    CodeModification.repository_id == repository_id,
                )
                .with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

            if modification is None:
                raise ValueError(
                    "Modification not found."
                )

            if modification.status != "applied":
                raise ValueError(
                    "Only an applied modification can be validated."
                )

            modification.status = "validated"
            modification.recovery_status = "not_started"

            db.commit()

            return {
                "validation": {
                    "status": "passed",
                    "passed": True,
                },
                "requires_bug_analysis": False,
            }

        app.dependency_overrides[get_db] = override_db

        app.dependency_overrides[
            get_current_user
        ] = override_user

        base_url = (
            f"/api/v1/agent-questions/"
            f"{project_id}/{repository_id}/"
            f"modifications/{modification_id}"
        )

        with (
            patch(
                f"{MODULE}._get_workspace_path",
                return_value=tmp_path,
            ),
            patch(
                f"{MODULE}.validation_service."
                "validate_applied_modification",
                side_effect=validate_modification,
            ) as validation,
        ):

            yield SimpleNamespace(
                engine=test_engine,
                target=target,
                modification_id=modification_id,
                approval_url=f"{base_url}/approve",
                reject_url=f"{base_url}/reject",
                rollback_url=f"{base_url}/rollback",
                validation=validation,
            )

    finally:

        app.dependency_overrides.pop(
            get_db,
            None,
        )

        app.dependency_overrides.pop(
            get_current_user,
            None,
        )

        if user_id is not None:

            with Session(test_engine) as db:

                user = db.get(User, user_id)

                if user is not None:
                    db.delete(user)
                    db.commit()


def concurrent_requests(url):

    barrier = Barrier(2)

    def send_request():

        with TestClient(app) as client:

            barrier.wait(timeout=15)

            response = client.post(url)

            return response.status_code

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        first = executor.submit(send_request)
        second = executor.submit(send_request)

        return sorted([
            first.result(timeout=60),
            second.result(timeout=60),
        ])


def concurrent_requests_pair(first_url, second_url):
    barrier = Barrier(2)

    def send_request(url):
        with TestClient(app) as client:
            barrier.wait(timeout=15)
            response = client.post(url)
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(send_request, first_url)
        second = executor.submit(send_request, second_url)
        return sorted([
            first.result(timeout=60),
            second.result(timeout=60),
        ])


def test_concurrent_approval_applies_only_once(
    concurrency_context,
):

    ctx = concurrency_context

    statuses = concurrent_requests(
        ctx.approval_url
    )

    assert statuses == [200, 409]

    assert ctx.target.read_text(
        encoding="utf-8",
    ) == "value = 2\n"

    ctx.validation.assert_called_once()

    with Session(ctx.engine) as db:

        modification = db.get(
            CodeModification,
            ctx.modification_id,
        )

        assert modification.status == "validated"
        assert modification.applied_content == "value = 2\n"
        assert modification.approved_at is not None
        assert modification.applied_at is not None


def test_concurrent_rejection_transitions_only_once(
    concurrency_context,
):
    ctx = concurrency_context

    statuses = concurrent_requests(ctx.reject_url)

    assert statuses == [200, 409]
    assert ctx.target.read_text(encoding="utf-8") == "value = 1\n"
    ctx.validation.assert_not_called()

    with Session(ctx.engine) as db:
        modification = db.get(
            CodeModification,
            ctx.modification_id,
        )

        assert modification.status == "rejected"
        assert modification.approval_required is False
        assert modification.approved_at is None
        assert modification.applied_at is None


def test_reject_corrective_proposal_resolves_parent_recovery(
    concurrency_context,
):
    ctx = concurrency_context

    with Session(ctx.engine) as db:
        parent = db.get(
            CodeModification,
            ctx.modification_id,
        )
        parent.status = "validation_failed"
        parent.applied_content = "value = 2\n"
        parent.recovery_status = "prepared"
        parent.recovery_attempt = 0

        child = CodeModification(
            repository_id=parent.repository_id,
            parent_modification_id=parent.id,
            recovery_attempt=1,
            recovery_status="not_started",
            file_path=parent.file_path,
            is_new_file=False,
            status="prepared",
            original_content=parent.applied_content,
            proposed_content="value = 3\n",
            diff="-value = 2\n+value = 3\n",
            approval_required=True,
        )
        db.add(child)
        db.commit()
        child_id = child.id

    reject_url = ctx.reject_url.rsplit("/", 2)[0]
    reject_url = f"{reject_url}/{child_id}/reject"

    with TestClient(app) as client:
        response = client.post(reject_url)

    assert response.status_code == 200
    assert ctx.target.read_text(encoding="utf-8") == "value = 1\n"

    with Session(ctx.engine) as db:
        parent = db.get(
            CodeModification,
            ctx.modification_id,
        )
        child = db.get(CodeModification, child_id)

        assert parent.recovery_status == "error"
        assert child.status == "rejected"
        assert child.approval_required is False


def test_concurrent_approval_and_rejection(
    concurrency_context,
):
    ctx = concurrency_context

    statuses = concurrent_requests_pair(
        ctx.approval_url,
        ctx.reject_url,
    )

    assert statuses == [200, 409]

    with Session(ctx.engine) as db:
        modification = db.get(
            CodeModification,
            ctx.modification_id,
        )

        file_content = ctx.target.read_text(encoding="utf-8")

        if modification.status == "validated":
            assert file_content == "value = 2\n"
            assert modification.approved_at is not None
            ctx.validation.assert_called_once()
        else:
            assert modification.status == "rejected"
            assert file_content == "value = 1\n"
            assert modification.approval_required is False
            assert modification.approved_at is None
            ctx.validation.assert_not_called()


def test_concurrent_rollback_restores_only_once(
    concurrency_context,
):

    ctx = concurrency_context

    with TestClient(app) as client:

        response = client.post(
            ctx.approval_url
        )

        assert response.status_code == 200

    statuses = concurrent_requests(
        ctx.rollback_url
    )

    assert statuses == [200, 409]

    assert ctx.target.read_text(
        encoding="utf-8",
    ) == "value = 1\n"

    with Session(ctx.engine) as db:

        modification = db.get(
            CodeModification,
            ctx.modification_id,
        )

        assert modification.status == "rolled_back"
        assert modification.rolled_back_at is not None
        assert modification.recovery_status == "not_started"


def test_concurrent_approval_and_rollback(
    concurrency_context,
):

    ctx = concurrency_context

    barrier = Barrier(2)

    def send_request(url):

        with TestClient(app) as client:

            barrier.wait(timeout=15)

            response = client.post(url)

            return response.status_code

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        approval = executor.submit(
            send_request,
            ctx.approval_url,
        )

        rollback = executor.submit(
            send_request,
            ctx.rollback_url,
        )

        approval_status = approval.result(
            timeout=60
        )

        rollback_status = rollback.result(
            timeout=60
        )

    assert approval_status == 200
    assert rollback_status in (200, 409)

    with Session(ctx.engine) as db:

        modification = db.get(
            CodeModification,
            ctx.modification_id,
        )

        actual_content = ctx.target.read_text(
            encoding="utf-8",
        )

        if rollback_status == 200:

            assert modification.status == "rolled_back"
            assert actual_content == "value = 1\n"
            assert modification.rolled_back_at is not None

        else:

            assert modification.status == "validated"
            assert actual_content == "value = 2\n"
            assert modification.rolled_back_at is None

def test_rolled_back_modification_cannot_be_approved(
    concurrency_context,
):

    ctx = concurrency_context

    with TestClient(app) as client:

        approval = client.post(
            ctx.approval_url
        )

        assert approval.status_code == 200

        rollback = client.post(
            ctx.rollback_url
        )

        assert rollback.status_code == 200

        repeated_approval = client.post(
            ctx.approval_url
        )

        assert repeated_approval.status_code == 409

    assert ctx.target.read_text(
        encoding="utf-8",
    ) == "value = 1\n"

    with Session(ctx.engine) as db:

        modification = db.get(
            CodeModification,
            ctx.modification_id,
        )

        assert modification.status == "rolled_back"

    ctx.validation.assert_called_once()
