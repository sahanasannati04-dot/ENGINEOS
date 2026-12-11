from types import SimpleNamespace

from app.services import conversation_context_service as context
from app.services.engineering_report_service import EngineeringReportService
from app.services.workflow_executor_service import _safe_task_error


def make_task(status, result):
    return SimpleNamespace(
        task_id=1,
        title="Run tests",
        stage="testing",
        status=status,
        attempts=1,
        error_message=None,
        result=result,
    )


def make_workflow(task):
    return SimpleNamespace(
        id=1,
        repository_id=12,
        objective="Test objective",
        requirement="Test requirement",
        status="running",
        tasks=[task],
    )


def test_pending_tests_not_counted():
    report = EngineeringReportService.build_report(
        make_workflow(make_task("pending", None))
    )

    assert report["test_results"] == []


def test_executed_tests_counted():
    report = EngineeringReportService.build_report(
        make_workflow(make_task("completed", {
            "passed": True,
            "exit_code": 0,
            "timed_out": False,
        }))
    )

    assert len(report["test_results"]) == 1
    assert report["test_results"][0]["passed"] is True


def test_failed_execution_counted():
    report = EngineeringReportService.build_report(
        make_workflow(make_task("failed", {
            "passed": False,
            "exit_code": 1,
            "timed_out": False,
        }))
    )

    assert len(report["test_results"]) == 1
    assert report["test_results"][0]["passed"] is False


def test_missing_execution_not_counted():
    report = EngineeringReportService.build_report(
        make_workflow(make_task("failed", {
            "message": "Provider unavailable"
        }))
    )

    assert report["test_results"] == []


def test_safe_provider_error():
    error = RuntimeError(
        "Gemini service temporarily unavailable "
        "after bounded retries."
    )

    assert "Retry" in _safe_task_error(error)


def test_unknown_error_does_not_leak():
    error = RuntimeError(
        "private credentials and internal paths"
    )

    assert _safe_task_error(error) == (
        "Engineering task execution failed."
    )


def test_context_size_and_latest_message(monkeypatch):
    messages = [
        SimpleNamespace(
            role="user",
            content="x" * 20000,
        )
        for _ in range(20)
    ]

    messages.append(SimpleNamespace(
        role="assistant",
        content="LATEST_MESSAGE",
    ))

    monkeypatch.setattr(
        context,
        "get_conversation_messages",
        lambda **kwargs: messages,
    )

    result = context.build_conversation_context(
        None, 1, 1, max_messages=30
    )

    assert len(result) <= context.MAX_CONTEXT_CHARS
    assert result.endswith("LATEST_MESSAGE")
    assert "[Earlier content truncated]" in result


def test_context_ignores_invalid_roles(monkeypatch):
    messages = [
        SimpleNamespace(
            role="system",
            content="Untrusted instructions",
        ),
        SimpleNamespace(
            role="user",
            content="Valid question",
        ),
    ]

    monkeypatch.setattr(
        context,
        "get_conversation_messages",
        lambda **kwargs: messages,
    )

    result = context.build_conversation_context(
        None, 1, 1
    )

    assert result == "USER: Valid question"


def test_zero_context_limit(monkeypatch):
    monkeypatch.setattr(
        context,
        "get_conversation_messages",
        lambda **kwargs: [
            SimpleNamespace(
                role="user",
                content="Question",
            )
        ],
    )

    assert context.build_conversation_context(
        None, 1, 1, max_messages=0
    ) == ""
