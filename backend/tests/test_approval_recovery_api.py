
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.main import app


MODULE = "app.api.v1.agent_questions"

APPROVAL_URL = (
    "/api/v1/agent-questions/1/1/modifications/1/approve"
)

REJECT_URL = (
    "/api/v1/agent-questions/1/1/modifications/1/reject"
)


@pytest.fixture
def approval_context(tmp_path):
    user = SimpleNamespace(
        id=1,
        email="test@example.com",
        full_name="Test User",
        is_active=True,
    )

    repository = SimpleNamespace(
        id=1,
        project_id=1,
        workspace_id="a" * 32,
    )

    modification = SimpleNamespace(
        id=1,
        repository_id=1,
        file_path="example.py",
        status="prepared",
        recovery_status="not_started",
        parent_modification_id=None,
        recovery_attempt=0,
        rolled_back_at=None,
        approval_required=True,
        original_content="value = 1\n",
        proposed_content="value = 2\n",
        applied_content=None,
        diff="",
        is_new_file=False,
        approved_at=None,
        applied_at=None,
        updated_at=None,
    )

    db = MagicMock()
    def scalar_result(statement):

        entity = statement.column_descriptions[0]["entity"]

        if entity.__name__ == "Repository":
            return repository

        if entity.__name__ == "CodeModification":
            return modification

        raise AssertionError(
            f"Unexpected database query: {statement}"
        )

    db.scalar.side_effect = scalar_result

    app.dependency_overrides[get_current_user] = (
        lambda: user
    )
    app.dependency_overrides[get_db] = (
        lambda: db
    )

    try:
        with (
            patch(
                f"{MODULE}.refresh_file_index",
                return_value=0,
            ),
            patch(
                f"{MODULE}._get_workspace_path",
                return_value=tmp_path,
            ),
            patch(
                f"{MODULE}.modification_service"
            ) as modification_service,
            patch(
                f"{MODULE}.validation_service"
            ) as validation_service,
            patch(
                f"{MODULE}.failure_recovery_service"
            ) as recovery_service,
            patch(
                f"{MODULE}.corrective_proposal_service"
            ) as corrective_service,
        ):
            corrective_service.prepare_correction.return_value = {
                "status": "prepared",
                "modification_id": 2,
                "approval_required": True,
                "applied": False,
            }

            modification_service.apply_modification.return_value = (
                SimpleNamespace(
                    applied_content="value = 2\n",
                )
            )

            def validate_modification(**kwargs):

                result = (
                    validation_service
                    .validate_applied_modification
                    .return_value
                )

                passed = result.get(
                    "validation", {}
                ).get("passed")

                if passed is True:
                    modification.status = "validated"
                    modification.recovery_status = "not_started"

                elif passed is False:
                    modification.status = "validation_failed"
                    modification.recovery_status = "pending"

                return result

            validation_service.validate_applied_modification.side_effect = (
                validate_modification
            )

            yield SimpleNamespace(
                client=TestClient(app),
                db=db,
                repository=repository,
                modification=modification,
                modification_service=modification_service,
                validation_service=validation_service,
                recovery_service=recovery_service,
                corrective_service=corrective_service,
            )

    finally:
        app.dependency_overrides.clear()


def test_failed_validation_triggers_recovery(
    approval_context,
):
    ctx = approval_context

    validation_result = {
        "validation": {
            "status": "failed",
            "passed": False,
            "stdout": "1 test failed",
            "stderr": "",
        },
        "requires_bug_analysis": True,
        "next_action": "bug_analysis",
    }

    recovery_context = MagicMock()

    recovery_result = {
        "modification_id": 1,
        "requires_bug_analysis": True,
        "next_action": "prepare_fix",
    }

    ctx.validation_service.validate_applied_modification.return_value = (
        validation_result
    )

    ctx.recovery_service.analyze_failure.return_value = (
        recovery_context
    )

    ctx.recovery_service.build_result.return_value = (
        recovery_result
    )

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["applied"] is True
    assert data["validation"]["validation"]["passed"] is False
    assert data["validation"]["recovery"] == recovery_result

    correction = data["validation"]["corrective_proposal"]

    assert correction["status"] == "prepared"
    assert data["recovery_status"] == "prepared"
    assert ctx.modification.recovery_status == "prepared"
    assert correction["modification_id"] == 2
    assert correction["approval_required"] is True
    assert correction["applied"] is False

    ctx.corrective_service.prepare_correction.assert_called_once_with(
        db=ctx.db,
        repository_id=1,
        modification_id=1,
        recovery_result=recovery_result,
    )

    ctx.modification_service.apply_modification.assert_called_once()

    ctx.recovery_service.analyze_failure.assert_called_once_with(
        db=ctx.db,
        repository_id=1,
        modification_id=1,
        validation_result=validation_result,
    )

    ctx.recovery_service.build_result.assert_called_once_with(
        recovery_context
    )

    ctx.modification_service.rollback_modification.assert_not_called()


def test_successful_validation_skips_recovery(
    approval_context,
):
    ctx = approval_context

    ctx.validation_service.validate_applied_modification.return_value = {
        "validation": {
            "status": "passed",
            "passed": True,
            "stdout": "All tests passed",
            "stderr": "",
        },
        "requires_bug_analysis": False,
        "next_action": "complete",
    }

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["applied"] is True
    assert data["validation"]["validation"]["passed"] is True
    assert data["status"] == "validated"
    assert data["recovery_status"] == "not_started"
    assert "recovery" not in data["validation"]

    ctx.recovery_service.analyze_failure.assert_not_called()
    ctx.recovery_service.build_result.assert_not_called()

    ctx.modification_service.rollback_modification.assert_not_called()


def test_recovery_exception_preserves_approved_modification(
    approval_context,
):
    ctx = approval_context

    ctx.validation_service.validate_applied_modification.return_value = {
        "validation": {
            "status": "failed",
            "passed": False,
            "stdout": "Test failed",
            "stderr": "",
        },
    }

    ctx.recovery_service.analyze_failure.side_effect = (
        RuntimeError("Recovery analysis failed")
    )

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["applied"] is True
    assert data["validation"]["recovery"]["status"] == "error"

    assert ctx.modification.status == "validation_failed"
    assert ctx.modification.recovery_status == "error"
    assert ctx.modification.applied_content == "value = 2\n"

    ctx.modification_service.apply_modification.assert_called_once()
    ctx.modification_service.rollback_modification.assert_not_called()


def test_approval_rejects_unavailable_repository(
    approval_context,
):
    ctx = approval_context

    ctx.db.scalar.side_effect = None
    ctx.db.scalar.return_value = None

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 404
    assert response.json()["detail"] == "Repository not found."

    ctx.modification_service.apply_modification.assert_not_called()

    ctx.validation_service.validate_applied_modification.assert_not_called()

    ctx.recovery_service.analyze_failure.assert_not_called()


def test_approval_rejects_already_applied_modification(
    approval_context,
):
    ctx = approval_context

    ctx.modification.status = "applied"

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 409

    assert response.json()["detail"] == (
        "Only a prepared modification can be approved."
    )

    ctx.modification_service.apply_modification.assert_not_called()

    ctx.validation_service.validate_applied_modification.assert_not_called()

    ctx.recovery_service.analyze_failure.assert_not_called()


def test_validation_exception_skips_recovery(
    approval_context,
):
    ctx = approval_context

    ctx.validation_service.validate_applied_modification.side_effect = (
        RuntimeError("Validation service unavailable")
    )

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["applied"] is True
    assert data["validation"]["status"] == "error"

    ctx.recovery_service.analyze_failure.assert_not_called()

    ctx.modification_service.rollback_modification.assert_not_called()


def test_approval_rejects_modification_without_required_approval(
    approval_context,
):
    ctx = approval_context

    ctx.modification.approval_required = False

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 409

    assert response.json()["detail"] == (
        "This modification does not require approval."
    )

    ctx.modification_service.apply_modification.assert_not_called()

    ctx.validation_service.validate_applied_modification.assert_not_called()

    ctx.recovery_service.analyze_failure.assert_not_called()


def test_reject_prepared_modification(approval_context):
    ctx = approval_context

    response = ctx.client.post(REJECT_URL)

    assert response.status_code == 200
    assert response.json() == {
        "repository_id": 1,
        "modification_id": 1,
        "file_path": "example.py",
        "status": "rejected",
        "rejected": True,
        "applied": False,
        "approval_required": False,
    }

    assert ctx.modification.status == "rejected"
    assert ctx.modification.approval_required is False
    ctx.db.commit.assert_called_once()
    ctx.modification_service.apply_modification.assert_not_called()
    ctx.modification_service.rollback_modification.assert_not_called()
    ctx.validation_service.validate_applied_modification.assert_not_called()


@pytest.mark.parametrize(
    ("state", "requires_approval"),
    [
        ("prepared", False),
        ("applied", True),
        ("validated", True),
        ("validation_failed", True),
        ("rolled_back", True),
        ("rejected", False),
    ],
)
def test_reject_requires_pending_approval(
    approval_context, state, requires_approval,
):
    ctx = approval_context
    ctx.modification.status = state
    ctx.modification.approval_required = requires_approval

    response = ctx.client.post(REJECT_URL)

    assert response.status_code == 409
    assert ctx.modification.status == state
    assert ctx.modification.approval_required is requires_approval
    ctx.db.commit.assert_not_called()
    ctx.modification_service.apply_modification.assert_not_called()
    ctx.validation_service.validate_applied_modification.assert_not_called()


def test_reject_invalid_new_file_correction(approval_context):
    ctx = approval_context
    child = ctx.modification
    child.parent_modification_id = 2
    child.is_new_file = True
    child.recovery_attempt = 1
    parent = SimpleNamespace(
        status="validation_failed",
        recovery_status="prepared",
        rolled_back_at=None,
        file_path=child.file_path,
        applied_content=child.original_content,
        recovery_attempt=0,
    )
    ctx.db.scalar.side_effect = [ctx.repository, child, parent, child]

    response = ctx.client.post(REJECT_URL)

    assert response.status_code == 409
    assert child.status == "prepared"
    assert parent.recovery_status == "prepared"
    ctx.db.commit.assert_not_called()


def test_rejection_database_failure_is_reported(approval_context):
    ctx = approval_context
    ctx.db.commit.side_effect = RuntimeError(
        "Database unavailable"
    )

    response = ctx.client.post(REJECT_URL)

    assert response.status_code == 503
    ctx.db.rollback.assert_called_once()



def test_corrective_proposal_failure_preserves_approval(
    approval_context,
):
    ctx = approval_context

    ctx.validation_service.validate_applied_modification.return_value = {
        "validation": {
            "status": "failed",
            "passed": False,
        },
    }

    ctx.recovery_service.build_result.return_value = {
        "requires_bug_analysis": True,
    }

    ctx.corrective_service.prepare_correction.side_effect = (
        RuntimeError("Generation failed")
    )

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["applied"] is True
    assert data["validation"]["corrective_proposal"]["status"] == "error"
    assert data["recovery_status"] == "error"
    assert ctx.modification.status == "validation_failed"

    ctx.modification_service.apply_modification.assert_called_once()
    ctx.modification_service.rollback_modification.assert_not_called()


def test_successful_validation_skips_corrective_proposal(
    approval_context,
):
    ctx = approval_context

    ctx.validation_service.validate_applied_modification.return_value = {
        "validation": {
            "status": "passed",
            "passed": True,
        },
    }

    response = ctx.client.post(APPROVAL_URL)

    assert response.status_code == 200
    assert "corrective_proposal" not in response.json()["validation"]

    ctx.corrective_service.prepare_correction.assert_not_called()
