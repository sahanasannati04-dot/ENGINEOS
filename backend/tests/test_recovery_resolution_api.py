
from types import SimpleNamespace

import pytest

from tests.test_approval_recovery_api import approval_context


RESOLUTION_URL = (
    "/api/v1/agent-questions/1/1/"
    "modifications/1/resolve-recovery"
)


@pytest.fixture
def resolution_context(approval_context):

    ctx = approval_context

    ctx.modification.status = "validation_failed"
    ctx.modification.recovery_status = "generating"
    ctx.modification.recovery_attempt = 0
    ctx.modification.applied_content = "value = 2\n"

    ctx.db.scalar.side_effect = [
        ctx.repository,
        ctx.modification,
        None,
    ]

    return ctx


@pytest.mark.parametrize(
    "recovery_status",
    ["pending", "generating", "error"],
)
def test_resolve_interrupted_recovery(
    resolution_context,
    recovery_status,
):

    ctx = resolution_context
    ctx.modification.recovery_status = recovery_status

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "validation_failed"
    assert data["recovery_status"] == "error"
    assert data["next_action"] == "manual_review"
    assert data["approval_required"] is False
    assert data["repository_files_modified"] is False
    assert data["corrective_modification_id"] is None

    ctx.db.commit.assert_called_once()

    ctx.modification_service.apply_modification.assert_not_called()
    ctx.modification_service.rollback_modification.assert_not_called()
    ctx.corrective_service.prepare_correction.assert_not_called()


def test_resolve_existing_corrective_proposal(
    resolution_context,
):

    ctx = resolution_context

    correction = SimpleNamespace(
        id=2,
        repository_id=1,
        file_path="example.py",
        recovery_attempt=1,
        original_content="value = 2\n",
        is_new_file=False,
        status="prepared",
    )

    ctx.db.scalar.side_effect = [
        ctx.repository,
        ctx.modification,
        correction,
    ]

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 200

    data = response.json()

    assert data["recovery_status"] == "prepared"
    assert data["corrective_modification_id"] == 2
    assert data["approval_required"] is True
    assert data["next_action"] == "await_approval"
    assert data["repository_files_modified"] is False

    ctx.modification_service.apply_modification.assert_not_called()


def test_rejected_corrective_proposal_resolves_to_manual_review(
    resolution_context,
):
    ctx = resolution_context
    correction = SimpleNamespace(
        id=2,
        repository_id=1,
        file_path="example.py",
        recovery_attempt=1,
        original_content="value = 2\n",
        is_new_file=False,
        status="rejected",
    )
    ctx.db.scalar.side_effect = [
        ctx.repository,
        ctx.modification,
        correction,
    ]

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 200
    data = response.json()
    assert data["recovery_status"] == "error"
    assert data["corrective_modification_id"] is None
    assert data["approval_required"] is False
    assert data["next_action"] == "manual_review"


@pytest.mark.parametrize(
    "field,value",
    [
        ("repository_id", 99),
        ("file_path", "different.py"),
        ("recovery_attempt", 2),
        ("original_content", "invalid content"),
        ("is_new_file", True),
    ],
)
def test_reject_invalid_corrective_linkage(
    resolution_context,
    field,
    value,
):

    ctx = resolution_context

    correction = SimpleNamespace(
        id=2,
        repository_id=1,
        file_path="example.py",
        recovery_attempt=1,
        original_content="value = 2\n",
        is_new_file=False,
        status="prepared",
    )

    setattr(correction, field, value)

    ctx.db.scalar.side_effect = [
        ctx.repository,
        ctx.modification,
        correction,
    ]

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Invalid corrective modification linkage."
    )

    ctx.db.commit.assert_not_called()


@pytest.mark.parametrize(
    "modification_status",
    ["prepared", "applied", "validated", "rolled_back"],
)
def test_reject_nonfailed_modification(
    resolution_context,
    modification_status,
):

    ctx = resolution_context

    ctx.modification.status = modification_status

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 409

    ctx.db.commit.assert_not_called()


@pytest.mark.parametrize(
    "recovery_status",
    ["not_started", "no_fix", "limit_reached"],
)
def test_reject_ineligible_recovery_state(
    resolution_context,
    recovery_status,
):

    ctx = resolution_context

    ctx.modification.recovery_status = recovery_status

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 409

    ctx.db.commit.assert_not_called()


def test_reject_unavailable_repository(
    resolution_context,
):

    ctx = resolution_context

    ctx.db.scalar.side_effect = None
    ctx.db.scalar.return_value = None

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 404
    assert response.json()["detail"] == "Repository not found."

    ctx.db.commit.assert_not_called()


def test_reject_missing_modification(
    resolution_context,
):

    ctx = resolution_context

    ctx.db.scalar.side_effect = [
        ctx.repository,
        None,
    ]

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 404

    ctx.db.commit.assert_not_called()


def test_resolution_database_failure(
    resolution_context,
):

    ctx = resolution_context

    ctx.db.commit.side_effect = RuntimeError(
        "Database unavailable"
    )

    response = ctx.client.post(RESOLUTION_URL)

    assert response.status_code == 503

    ctx.db.rollback.assert_called_once()

    ctx.modification_service.apply_modification.assert_not_called()
    ctx.modification_service.rollback_modification.assert_not_called()
