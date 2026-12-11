from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from app.services import agent_question_service
from app.services.repository_intelligence import rag_service

@pytest.fixture(
    params=[
        (
            rag_service,
            "answer_repository_question",
            "build_rag_context",
        ),
        (
            agent_question_service,
            "answer_agent_question",
            "answer_with_tools",
        ),
    ],
    ids=["rag", "agent"],
)
def service(request):
    module, function_name, downstream_name = request.param

    return (
        module,
        getattr(module, function_name),
        downstream_name,
    )

@pytest.mark.parametrize(
    "scenario",
    [
        "missing_user",
        "missing_conversation",
        "wrong_repository",
        "unbound_conversation",
    ],
)
def test_invalid_conversation_rejected_before_ai(
    service,
    scenario,
):
    module, answer, downstream_name = service

    user_id = 1
    conversation = None

    if scenario == "missing_user":
        user_id = None

    elif scenario == "wrong_repository":
        conversation = SimpleNamespace(
            id=10,
            repository_id=999,
        )

    elif scenario == "unbound_conversation":
        conversation = SimpleNamespace(
            id=10,
            repository_id=None,
        )

    with (
        patch.object(
            module,
            "get_conversation",
            return_value=conversation,
        ) as lookup,

        patch.object(
            module,
            "classify_intent",
        ) as classifier,

        patch.object(
            module,
            downstream_name,
        ) as downstream,

        patch.object(
            module,
            "add_message",
        ) as save_message,
    ):
        with pytest.raises(ValueError):
            answer(
                db=Mock(),
                repository_id=100,
                question="Explain this repository.",
                conversation_id=10,
                user_id=user_id,
            )

        classifier.assert_not_called()
        downstream.assert_not_called()
        save_message.assert_not_called()

        if user_id is None:
            lookup.assert_not_called()
        else:
            lookup.assert_called_once()

def test_valid_conversation_authorized_before_ai(
    service,
):
    module, answer, downstream_name = service

    db = Mock()
    events = []

    conversation = SimpleNamespace(
        id=10,
        repository_id=100,
        messages=[],
    )

    def lookup(**kwargs):
        events.append("authorization")
        return conversation

    def classify(question):
        events.append("classification")
        raise RuntimeError("Stop after classification")

    with (
        patch.object(
            module,
            "get_conversation",
            side_effect=lookup,
        ) as get_conversation,

        patch.object(
            module,
            "classify_intent",
            side_effect=classify,
        ),

        patch.object(
            module,
            downstream_name,
        ) as downstream,

        patch.object(
            module,
            "add_message",
        ) as save_message,
    ):
        with pytest.raises(
            RuntimeError,
            match="Stop after classification",
        ):
            answer(
                db=db,
                repository_id=100,
                question="Explain this repository.",
                conversation_id=10,
                user_id=1,
            )

        assert events == [
            "authorization",
            "classification",
        ]

        get_conversation.assert_called_once_with(
            db=db,
            conversation_id=10,
            user_id=1,
        )

        downstream.assert_not_called()
        save_message.assert_not_called()