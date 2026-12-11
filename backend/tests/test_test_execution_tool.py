from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services.tools.test_execution_tool import (
    ExecutionToolError,
    prepare_test_execution,
)


@pytest.fixture
def setup_execution(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    repository = SimpleNamespace(id=7, workspace_id="a" * 32)

    db = Mock()
    db.scalar.return_value = repository

    workspace_service = Mock()
    workspace_service.get_workspace_path.return_value = workspace
    monkeypatch.setattr(
        "app.services.tools.test_execution_tool.RepositoryWorkspaceService",
        lambda: workspace_service,
    )

    result = SimpleNamespace(
        command=["python", "-m", "pytest"],
        exit_code=0,
        stdout="5 passed",
        stderr="",
        passed=True,
        timed_out=False,
    )
    execution_service = Mock()
    execution_service.execute_tests.return_value = result
    monkeypatch.setattr(
        "app.services.tools.test_execution_tool.RepositoryTestExecutionService",
        lambda: execution_service,
    )

    return db, workspace, execution_service


def test_execution_uses_database_repository_and_resolved_workspace(setup_execution):
    db, workspace, service = setup_execution
    result = prepare_test_execution(db=db, repository_id=7)

    assert result["passed"] is True
    service.execute_tests.assert_called_once_with(
        workspace_path=str(workspace.resolve()),
        test_target=None,
    )


def test_execution_rejects_missing_repository(setup_execution):
    db, _, service = setup_execution
    db.scalar.return_value = None

    with pytest.raises(ExecutionToolError, match="Repository does not exist"):
        prepare_test_execution(db=db, repository_id=999)

    service.execute_tests.assert_not_called()


@pytest.mark.parametrize(
    "workspace_id",
    [None, "", "../outside", "not-a-uuid"],
)
def test_execution_rejects_invalid_workspace_id(setup_execution, workspace_id):
    db, _, service = setup_execution
    db.scalar.return_value.workspace_id = workspace_id

    with pytest.raises(ExecutionToolError, match="workspace ID is invalid"):
        prepare_test_execution(db=db, repository_id=7)

    service.execute_tests.assert_not_called()


def test_execution_rejects_missing_workspace(setup_execution):
    db, workspace, service = setup_execution
    workspace.rmdir()

    with pytest.raises(ExecutionToolError, match="workspace does not exist"):
        prepare_test_execution(db=db, repository_id=7)

    service.execute_tests.assert_not_called()


def test_execution_rejects_non_string_target(setup_execution):
    db, _, service = setup_execution

    with pytest.raises(ExecutionToolError, match="test_target must be a string"):
        prepare_test_execution(db=db, repository_id=7, test_target=123)

    service.execute_tests.assert_not_called()


@pytest.mark.parametrize(
    "target",
    [
        "../outside.py",
        "tests/../../outside.py",
        "C:/outside.py",
        "\\\\server\\share\\file.py",
        "-k",
        "--collect-only",
    ],
)
def test_execution_rejects_unsafe_targets(setup_execution, target):
    db, workspace, service = setup_execution
    (workspace / "tests").mkdir()

    with pytest.raises(ExecutionToolError):
        prepare_test_execution(db=db, repository_id=7, test_target=target)

    service.execute_tests.assert_not_called()


def test_execution_rejects_null_character(setup_execution):
    db, _, service = setup_execution

    with pytest.raises(ExecutionToolError, match="invalid character"):
        prepare_test_execution(
            db=db,
            repository_id=7,
            test_target="tests/test_api.py" + chr(0),
        )

    service.execute_tests.assert_not_called()


def test_execution_rejects_missing_target(setup_execution):
    db, _, service = setup_execution

    with pytest.raises(ExecutionToolError, match="does not exist"):
        prepare_test_execution(db=db, repository_id=7, test_target="tests/missing.py")

    service.execute_tests.assert_not_called()


def test_execution_accepts_existing_pytest_node_id(setup_execution):
    db, workspace, service = setup_execution
    tests_dir = workspace / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_api.py").write_text(
        "def test_example(): pass",
        encoding="utf-8",
    )

    result = prepare_test_execution(
        db=db,
        repository_id=7,
        test_target="tests/test_api.py::test_example",
    )

    assert result["passed"] is True
    service.execute_tests.assert_called_once_with(
        workspace_path=str(workspace.resolve()),
        test_target="tests/test_api.py::test_example",
    )


def test_execution_rejects_symlink_escape(setup_execution, tmp_path):
    db, workspace, service = setup_execution
    outside = tmp_path / "outside.py"
    outside.write_text("print('outside')", encoding="utf-8")
    try:
        (workspace / "escape.py").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not permitted in this Windows environment.")

    with pytest.raises(ExecutionToolError, match="stay inside"):
        prepare_test_execution(db=db, repository_id=7, test_target="escape.py")

    service.execute_tests.assert_not_called()


def test_execution_returns_failure_and_timeout_results(setup_execution):
    db, _, service = setup_execution
    service.execute_tests.return_value = SimpleNamespace(
        command=["python", "-m", "pytest"],
        exit_code=124,
        stdout="",
        stderr="Execution timed out",
        passed=False,
        timed_out=True,
    )

    result = prepare_test_execution(db=db, repository_id=7)

    assert result["passed"] is False
    assert result["timed_out"] is True
    assert result["exit_code"] == 124
