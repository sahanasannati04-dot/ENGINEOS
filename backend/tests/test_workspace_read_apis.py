
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core.dependencies import get_current_user
from app.main import app

from tests.test_modification_concurrency_api import (
    concurrency_context,
)


def get_review_urls(context):
    approval_url = context.approval_url

    detail_url = approval_url.rsplit("/", 1)[0]
    list_url = detail_url.rsplit("/", 1)[0]

    repository_id = int(
        list_url.split("/")[-2]
    )

    history_url = (
        "/api/v1/conversations/repository/"
        f"{repository_id}"
    )

    return detail_url, list_url, history_url


def test_list_saved_modifications(
    concurrency_context,
):
    detail_url, list_url, _ = get_review_urls(
        concurrency_context
    )

    with TestClient(app) as client:
        response = client.get(list_url)

    assert response.status_code == 200

    modifications = response.json()

    assert isinstance(modifications, list)
    assert len(modifications) >= 1

    modification_id = int(
        detail_url.rsplit("/", 1)[-1]
    )

    modification = next(
        item
        for item in modifications
        if item["modification_id"] == modification_id
    )

    assert modification["status"] == "prepared"
    assert modification["approval_required"] is True
    assert "original_content" not in modification
    assert "proposed_content" not in modification
    assert "diff" not in modification


def test_read_complete_modification(
    concurrency_context,
):
    detail_url, _, _ = get_review_urls(
        concurrency_context
    )

    with TestClient(app) as client:
        response = client.get(detail_url)

    assert response.status_code == 200

    modification = response.json()

    assert modification["status"] == "prepared"
    assert modification["approval_required"] is True
    assert modification["original_content"]
    assert modification["proposed_content"]
    assert modification["diff"]

    assert (
        modification["original_content"]
        != modification["proposed_content"]
    )


def test_missing_modification_returns_404(
    concurrency_context,
):
    _, list_url, _ = get_review_urls(
        concurrency_context
    )

    with TestClient(app) as client:
        response = client.get(
            f"{list_url}/2147483647"
        )

    assert response.status_code == 404


def test_repository_conversation_history(
    concurrency_context,
):
    _, _, history_url = get_review_urls(
        concurrency_context
    )

    repository_id = int(
        history_url.rsplit("/", 1)[-1]
    )

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/conversations",
            json={
                "repository_id": repository_id,
                "title": "Workspace history test",
            },
        )

        assert created.status_code == 201

        conversation_id = created.json()["id"]

        response = client.get(history_url)

        assert response.status_code == 200

        conversations = response.json()

        assert any(
            conversation["id"] == conversation_id
            and conversation["repository_id"]
            == repository_id
            for conversation in conversations
        )


def test_workspace_reads_reject_other_users(
    concurrency_context,
):
    detail_url, list_url, history_url = (
        get_review_urls(concurrency_context)
    )

    original_override = app.dependency_overrides[
        get_current_user
    ]

    app.dependency_overrides[
        get_current_user
    ] = lambda: SimpleNamespace(
        id=-1,
        is_active=True,
        is_superuser=False,
    )

    try:
        with TestClient(app) as client:
            for url in (
                detail_url,
                list_url,
                history_url,
            ):
                response = client.get(url)

                assert response.status_code == 404

    finally:
        app.dependency_overrides[
            get_current_user
        ] = original_override



def test_conversation_creation_rejects_other_users(
    concurrency_context,
):
    _, _, history_url = get_review_urls(
        concurrency_context
    )

    repository_id = int(
        history_url.rsplit("/", 1)[-1]
    )

    original_override = app.dependency_overrides[
        get_current_user
    ]

    app.dependency_overrides[
        get_current_user
    ] = lambda: SimpleNamespace(
        id=-1,
        is_active=True,
        is_superuser=False,
    )

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/conversations",
                json={
                    "repository_id": repository_id,
                    "title": "Unauthorized conversation",
                },
            )

        assert response.status_code == 404

    finally:
        app.dependency_overrides[
            get_current_user
        ] = original_override
