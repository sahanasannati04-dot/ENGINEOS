from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.services.llm import gemini_provider as module


@pytest.fixture
def provider(monkeypatch):
    settings = SimpleNamespace(
        gemini_api_key="test-key",
        gemini_model="primary",
        gemini_fallback_models="backup,primary",
        gemini_timeout_ms=20000,
        gemini_max_retries=2,
    )

    monkeypatch.setattr(
        module, "get_settings", lambda: settings
    )

    client = Mock()

    monkeypatch.setattr(
        module.genai, "Client", Mock(return_value=client)
    )

    monkeypatch.setattr(module.time, "sleep", Mock())

    return module.GeminiProvider(), client.interactions.create


def test_fallback(provider):
    p, call = provider
    call.side_effect = [
        RuntimeError("503"),
        SimpleNamespace(output_text="ok"),
    ]

    assert p.generate("question") == "ok"
    assert [
        c.kwargs["model"] for c in call.call_args_list
    ] == ["primary", "backup"]


def test_bounded_attempts(provider):
    p, call = provider
    call.side_effect = RuntimeError("503")

    with pytest.raises(RuntimeError, match="bounded retries"):
        p.generate("question")

    assert call.call_count == 3


def test_daily_quota_stops(provider):
    p, call = provider
    call.side_effect = RuntimeError("429 daily quota")

    with pytest.raises(RuntimeError, match="daily quota"):
        p.generate("question")

    assert call.call_count == 1


def test_rate_limit_fallback(provider):
    p, call = provider
    call.side_effect = [
        RuntimeError("429 RESOURCE_EXHAUSTED"),
        SimpleNamespace(output_text="ok"),
    ]

    assert p.generate("question") == "ok"
    assert call.call_count == 2


def test_nonretryable(provider):
    p, call = provider
    call.side_effect = RuntimeError("401 invalid credentials")

    with pytest.raises(RuntimeError, match="could not complete"):
        p.generate("question")

    assert call.call_count == 1


def test_blank_prompt(provider):
    p, call = provider

    assert p.generate(" ") == ""
    call.assert_not_called()



@pytest.mark.parametrize(
    "error_name",
    ["APITimeoutError", "APIConnectionError"],
)
def test_sdk_transport_failure_uses_fallback(
    provider, error_name
):
    p, call = provider
    error_type = type(
        error_name, (Exception,), {}
    )

    call.side_effect = [
        error_type("SDK transport failure"),
        SimpleNamespace(output_text="ok"),
    ]

    assert p.generate("question") == "ok"
    assert call.call_count == 2
    assert call.call_args.kwargs["model"] == "backup"
