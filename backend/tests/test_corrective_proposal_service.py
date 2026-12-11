
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from app.services.modification.corrective_proposal_service import (
    CorrectiveProposalService,
)


MODULE = (
    "app.services.modification.corrective_proposal_service"
)


@pytest.fixture
def setup_service():
    db = Mock()

    source = SimpleNamespace(
        id=10,
        recovery_attempt=0,
        parent_modification_id=None,
        repository_id=1,
        status="validation_failed",
        file_path="example.py",
        applied_content="value = 0\n",
    )

    db.scalar.return_value = source

    def scalar_result(statement):
        if "FOR UPDATE" in str(statement):
            return db.scalar.return_value

        return None

    db.scalar.side_effect = scalar_result

    provider = Mock()

    provider.generate.return_value = json.dumps({
        "action": "prepare_fix",
        "reason": "Correct the invalid value.",
        "proposed_content": "value = 1\n",
    })

    recovery = {
        "requires_bug_analysis": True,
        "bug_description": "Validation failed.",
        "test_output": "AssertionError",
        "context": "Relevant source code",
    }

    service = CorrectiveProposalService(
        provider=provider,
    )

    return service, db, provider, recovery


def test_prepare_corrective_proposal(setup_service):
    service, db, provider, recovery = setup_service

    proposal = SimpleNamespace(
        file_path="example.py",
        original_content="value = 0\n",
        proposed_content="value = 1\n",
        diff="-value = 0\n+value = 1",
        is_new_file=False,
    )

    with (
        patch(
            f"{MODULE}._get_repository_workspace_path",
            return_value="workspace",
        ),
        patch(
            f"{MODULE}._build_proposal",
            return_value=proposal,
        ),
        patch(
            f"{MODULE}._persist_prepared_modification",
            return_value=SimpleNamespace(id=20),
        ) as persist,
    ):
        result = service.prepare_correction(
            db, 1, 10, recovery
        )

    assert result["status"] == "prepared"
    assert result["modification_id"] == 20
    assert result["source_modification_id"] == 10
    assert result["approval_required"] is True
    assert result["applied"] is False

    persist.assert_called_once()

    assert persist.call_args.kwargs[
        "parent_modification_id"
    ] == 10

    assert persist.call_args.kwargs[
        "recovery_attempt"
    ] == 1

    assert result["recovery_attempt"] == 1


def test_reject_missing_modification(setup_service):
    service, db, provider, recovery = setup_service

    db.scalar.return_value = None

    with pytest.raises(ValueError, match="not found"):
        service.prepare_correction(db, 1, 10, recovery)

    provider.generate.assert_not_called()


def test_reject_successful_modification(setup_service):
    service, db, provider, recovery = setup_service

    db.scalar.return_value.status = "validated"

    with pytest.raises(ValueError, match="Only failed"):
        service.prepare_correction(db, 1, 10, recovery)

    provider.generate.assert_not_called()


def test_skip_unnecessary_recovery(setup_service):
    service, db, provider, recovery = setup_service

    recovery["requires_bug_analysis"] = False

    result = service.prepare_correction(
        db, 1, 10, recovery
    )

    assert result["status"] == "not_required"

    provider.generate.assert_not_called()


def test_no_fix_response(setup_service):
    service, db, provider, recovery = setup_service

    provider.generate.return_value = json.dumps({
        "action": "no_fix",
        "reason": "Additional investigation is required.",
    })

    with (
        patch(
            f"{MODULE}._get_repository_workspace_path",
            return_value="workspace",
        ),
        patch(
            f"{MODULE}._persist_prepared_modification"
        ) as persist,
    ):
        result = service.prepare_correction(
            db, 1, 10, recovery
        )

    assert result["status"] == "no_fix"

    persist.assert_not_called()


def test_reject_invalid_json(setup_service):
    service, db, provider, recovery = setup_service

    provider.generate.return_value = "invalid JSON"

    with patch(
        f"{MODULE}._get_repository_workspace_path",
        return_value="workspace",
    ):
        with pytest.raises(ValueError, match="valid JSON"):
            service.prepare_correction(db, 1, 10, recovery)


def test_reject_unauthorized_action(setup_service):
    service, db, provider, recovery = setup_service

    provider.generate.return_value = json.dumps({
        "action": "apply",
        "reason": "Apply automatically.",
    })

    with patch(
        f"{MODULE}._get_repository_workspace_path",
        return_value="workspace",
    ):
        with pytest.raises(ValueError, match="Unsupported"):
            service.prepare_correction(db, 1, 10, recovery)


def test_detect_file_conflict(setup_service):
    service, db, provider, recovery = setup_service

    proposal = SimpleNamespace(
        original_content="value = 99\n",
        is_new_file=False,
    )

    with (
        patch(
            f"{MODULE}._get_repository_workspace_path",
            return_value="workspace",
        ),
        patch(
            f"{MODULE}._build_proposal",
            return_value=proposal,
        ),
        patch(
            f"{MODULE}._persist_prepared_modification"
        ) as persist,
    ):
        result = service.prepare_correction(
            db, 1, 10, recovery
        )

    assert result["status"] == "conflict"

    persist.assert_not_called()


def test_unchanged_correction(setup_service):
    service, db, provider, recovery = setup_service

    provider.generate.return_value = json.dumps({
        "action": "prepare_fix",
        "reason": "No changes.",
        "proposed_content": "value = 0\n",
    })

    with (
        patch(
            f"{MODULE}._get_repository_workspace_path",
            return_value="workspace",
        ),
        patch(
            f"{MODULE}._persist_prepared_modification"
        ) as persist,
    ):
        result = service.prepare_correction(
            db, 1, 10, recovery
        )

    assert result["status"] == "no_fix"

    persist.assert_not_called()


def test_parse_fenced_json():
    response = (
        '```json\n'
        '{"action":"no_fix","reason":"Insufficient context"}'
        '\n```'
    )

    result = CorrectiveProposalService._parse_response(
        response
    )

    assert result["action"] == "no_fix"



def test_recovery_limit_reached(setup_service):
    service, db, provider, recovery = setup_service

    db.scalar.return_value.recovery_attempt = 2

    result = service.prepare_correction(
        db, 1, 10, recovery
    )

    assert result["status"] == "recovery_limit_reached"
    assert result["next_action"] == "manual_review"

    provider.generate.assert_not_called()


def test_second_recovery_attempt(setup_service):
    service, db, provider, recovery = setup_service

    db.scalar.return_value.recovery_attempt = 1

    proposal = SimpleNamespace(
        file_path="example.py",
        original_content="value = 0\n",
        proposed_content="value = 1\n",
        diff="corrected value",
        is_new_file=False,
    )

    with (
        patch(
            f"{MODULE}._get_repository_workspace_path",
            return_value="workspace",
        ),
        patch(
            f"{MODULE}._build_proposal",
            return_value=proposal,
        ),
        patch(
            f"{MODULE}._persist_prepared_modification",
            return_value=SimpleNamespace(id=30),
        ) as persist,
    ):
        result = service.prepare_correction(
            db, 1, 10, recovery
        )

    assert result["recovery_attempt"] == 2

    assert persist.call_args.kwargs[
        "recovery_attempt"
    ] == 2


def test_reject_invalid_recovery_attempt(setup_service):
    service, db, provider, recovery = setup_service

    db.scalar.return_value.recovery_attempt = -1

    with pytest.raises(
        ValueError,
        match="Invalid recovery attempt",
    ):
        service.prepare_correction(
            db, 1, 10, recovery
        )

    provider.generate.assert_not_called()


def test_existing_correction_is_reused(setup_service):
    service, db, provider, recovery = setup_service

    source = db.scalar.return_value

    existing = SimpleNamespace(
        id=20,
        repository_id=1,
        file_path="example.py",
        original_content="value = 0\n",
        recovery_attempt=1,
        status="prepared",
    )

    db.scalar.side_effect = [source, existing]

    result = service.prepare_correction(
        db, 1, 10, recovery
    )

    assert result["status"] == "already_exists"
    assert result["modification_id"] == 20
    assert result["approval_required"] is True

    provider.generate.assert_not_called()


def test_reject_cross_repository_correction(setup_service):
    service, db, provider, recovery = setup_service

    source = db.scalar.return_value

    existing = SimpleNamespace(
        id=20,
        repository_id=999,
        file_path="example.py",
        recovery_attempt=1,
    )

    db.scalar.side_effect = [source, existing]

    with pytest.raises(
        ValueError,
        match="Invalid corrective modification linkage",
    ):
        service.prepare_correction(
            db, 1, 10, recovery
        )

    provider.generate.assert_not_called()
