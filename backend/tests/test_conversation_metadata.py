import json
from types import SimpleNamespace
from unittest.mock import patch

from app.services.conversation_metadata import (
    normalize_tool_steps,
    normalize_sources,
)
from app.services.agent_response_service import (
    answer_with_tools,
)

def test_old_metadata_remains_compatible():
    assert normalize_tool_steps(None) is None
    assert normalize_sources(None) is None

def test_tool_history_is_json_safe():
    steps = [{
        "step": 1,
        "tool_name": "inspect_symbol",
        "arguments": {
            "symbol_name": "Session",
            "db": object(),
        },
        "result": {"found": True},
    }]

    result = normalize_tool_steps(steps)

    assert result[0]["tool_name"] == "inspect_symbol"
    assert result[0]["result"]["found"] is True
    assert "db" not in result[0]["arguments"]

    json.dumps(result, allow_nan=False)

def test_large_tool_result_is_bounded():
    result = normalize_tool_steps([{
        "tool_name": "inspect_file",
        "arguments": {"path": "example.py"},
        "result": "x" * 300000,
    }])

    assert result[0]["result"]["truncated"] is True

def test_nonserializable_result_is_omitted():
    result = normalize_tool_steps([{
        "tool_name": "inspect_file",
        "arguments": {},
        "result": object(),
    }])

    assert result[0]["result"]["omitted"] is True

def test_tool_step_count_is_bounded():
    steps = [
        {
            "tool_name": "inspect_file",
            "arguments": {},
            "result": {},
        }
        for _ in range(20)
    ]

    assert len(normalize_tool_steps(steps)) == 5

def test_sources_preserve_attribution():
    sources = [{
        "path": "example.py",
        "symbol_name": "example",
        "start_line": 10,
        "end_line": 20,
        "chunk_type": "function",
        "relevance_score": 0.9,
    }]

    assert normalize_sources(sources) == sources

def test_nonfinite_source_score_is_normalized():
    result = normalize_sources([{
        "path": "example.py",
        "relevance_score": float("nan"),
    }])

    assert result[0]["relevance_score"] == 0.0

def test_repository_question_cannot_use_ungrounded_answer():
    with patch(
        "app.services.agent_response_service.run_agent_tool",
        return_value={"action": "direct_answer"},
    ), patch(
        "app.services.repository_intelligence.rag_context.build_rag_context",
        return_value=SimpleNamespace(chunks=[]),
    ), patch(
        "app.services.agent_response_service.GeminiProvider",
    ) as provider:

        result = answer_with_tools(
            db=None,
            repository_id=1,
            user_request="Explain Session.",
            require_repository_evidence=True,
        )

    assert result["action"] == "insufficient_evidence"
    assert result["steps"] == []
    provider.assert_not_called()

def test_repository_direct_answer_retrieves_evidence():
    chunk = SimpleNamespace(
        path="example.py",
        symbol_name="example",
        start_line=1,
        end_line=3,
    )

    evidence = SimpleNamespace(
        chunks=[chunk],
        context_text="def example(): return 1",
    )

    with patch(
        "app.services.agent_response_service.run_agent_tool",
        return_value={"action": "direct_answer"},
    ), patch(
        "app.services.repository_intelligence.rag_context.build_rag_context",
        return_value=evidence,
    ) as retrieval, patch(
        "app.services.agent_response_service.GeminiProvider",
    ) as provider:

        provider.return_value.generate.return_value = (
            "example returns 1."
        )

        result = answer_with_tools(
            db=None,
            repository_id=1,
            user_request="Explain example.",
            require_repository_evidence=True,
        )

    retrieval.assert_called_once()

    assert result["action"] == "tool_call"
    assert len(result["steps"]) == 1

    assert result["steps"][0]["tool_name"] == (
        "repository_context_retrieval"
    )

    prompt = (
        provider.return_value.generate.call_args.kwargs["prompt"]
    )

    assert "def example(): return 1" in prompt


def test_sensitive_nested_metadata_is_removed():
    steps = [{
        "tool_name": "inspect_repository",
        "arguments": {},
        "result": {
            "repository_path": "private-workspace",
            "nested": {
                "api_key": "test-secret",
                "found": True,
            },
        },
    }]

    result = normalize_tool_steps(steps)[0]["result"]

    assert "repository_path" not in result
    assert "api_key" not in result["nested"]
    assert result["nested"]["found"] is True

def test_conversation_metadata_database_roundtrip(db_session):
    from app.models.user import User
    from app.models.conversation import Conversation
    from app.models.conversation_message import (
        ConversationMessage,
    )
    from app.schemas.conversation import (
        ConversationMessageResponse,
    )
    from app.services.conversation_service import (
        add_message,
        get_conversation,
    )

    user = User(
        email="metadata-roundtrip@test.local",
        full_name="Metadata Test User",
        hashed_password="test-password-hash",
    )

    other_user = User(
        email="metadata-other@test.local",
        full_name="Other Test User",
        hashed_password="test-password-hash",
    )

    db_session.add_all([user, other_user])
    db_session.flush()

    conversation = Conversation(
        user_id=user.id,
        title="Metadata persistence test",
    )

    db_session.add(conversation)
    db_session.flush()

    conversation_id = conversation.id
    user_id = user.id
    other_user_id = other_user.id

    steps = [{
        "step": 1,
        "tool_name": "inspect_symbol",
        "arguments": {
            "symbol_name": "example",
        },
        "result": {
            "found": True,
        },
    }]

    sources = [{
        "path": "example.py",
        "symbol_name": "example",
        "start_line": 1,
        "end_line": 3,
        "chunk_type": "function",
        "relevance_score": 0.95,
    }]

    user_message = add_message(
        db=db_session,
        conversation_id=conversation_id,
        role="user",
        content="Explain example.",
        tool_steps=steps,
        sources=sources,
    )

    assistant_message = add_message(
        db=db_session,
        conversation_id=conversation_id,
        role="assistant",
        content="Example returns a value.",
        tool_steps=steps,
        sources=sources,
    )

    user_message_id = user_message.id
    assistant_message_id = assistant_message.id

    db_session.expunge_all()

    restored_user = db_session.get(
        ConversationMessage,
        user_message_id,
    )

    restored_assistant = db_session.get(
        ConversationMessage,
        assistant_message_id,
    )

    assert restored_user.tool_steps is None
    assert restored_user.sources is None

    assert restored_assistant.tool_steps == steps
    assert restored_assistant.sources == sources

    response = ConversationMessageResponse.model_validate(
        restored_assistant
    )

    assert response.tool_steps == steps
    assert response.sources == sources

    assert get_conversation(
        db=db_session,
        conversation_id=conversation_id,
        user_id=user_id,
    ) is not None

    assert get_conversation(
        db=db_session,
        conversation_id=conversation_id,
        user_id=other_user_id,
    ) is None
