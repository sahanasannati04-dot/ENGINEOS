from pathlib import Path

import pytest

from app.services.tools.code_modification_service import (
    AppliedModification,
    CodeModificationConflictError,
    CodeModificationFileError,
    CodeModificationService,
    CodeModificationValidationError,
)


@pytest.fixture
def service():
    return CodeModificationService()


@pytest.fixture
def repository(tmp_path):
    repository_path = tmp_path / "repository"
    repository_path.mkdir()

    (repository_path / "app.py").write_text(
        "def hello():\n"
        "    return 'hello'\n",
        encoding="utf-8",
    )

    return repository_path


def test_read_file_returns_repository_file_content(
    service,
    repository,
):
    content = service.read_file(
        repository_path=str(repository),
        file_path="app.py",
    )

    assert content == (
        "def hello():\n"
        "    return 'hello'\n"
    )


def test_prepare_modification_generates_diff_without_writing_file(
    service,
    repository,
):
    proposed_content = (
        "def hello():\n"
        "    return 'hello world'\n"
    )

    result = service.prepare_modification(
        repository_path=str(repository),
        file_path="app.py",
        proposed_content=proposed_content,
    )

    assert result.original_content == (
        "def hello():\n"
        "    return 'hello'\n"
    )

    assert result.proposed_content == proposed_content
    assert result.diff != ""
    assert "-    return 'hello'" in result.diff
    assert "+    return 'hello world'" in result.diff
    assert result.is_new_file is False

    actual_content = (
        repository / "app.py"
    ).read_text(encoding="utf-8")

    assert actual_content == result.original_content


def test_identical_content_is_rejected(service, repository):
    target = repository / "app.py"
    original = target.read_text(encoding="utf-8")
    with pytest.raises(CodeModificationValidationError, match="no changes"):
        service.prepare_modification(str(repository), "app.py", original)
    assert target.read_text(encoding="utf-8") == original



def test_rejects_absolute_file_path(
    service,
    repository,
):
    with pytest.raises(
        CodeModificationValidationError,
        match="file_path must be relative",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path=str(
                Path(repository) / "app.py"
            ),
        )


def test_rejects_path_traversal(
    service,
    repository,
):
    with pytest.raises(
        CodeModificationValidationError,
        match="must remain inside the repository",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path="../outside.py",
        )


def test_rejects_nested_path_traversal(
    service,
    repository,
):
    nested_directory = repository / "nested"
    nested_directory.mkdir()

    with pytest.raises(
        CodeModificationValidationError,
        match="must remain inside the repository",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path="nested/../../outside.py",
        )


def test_rejects_missing_repository(
    service,
    tmp_path,
):
    missing_repository = (
        tmp_path / "does-not-exist"
    )

    with pytest.raises(
        CodeModificationFileError,
        match="Repository path does not exist",
    ):
        service.read_file(
            repository_path=str(missing_repository),
            file_path="app.py",
        )


def test_rejects_missing_file(
    service,
    repository,
):
    with pytest.raises(
        CodeModificationFileError,
        match="Target file does not exist",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path="missing.py",
        )


def test_rejects_directory_as_file(
    service,
    repository,
):
    directory = repository / "folder"
    directory.mkdir()

    with pytest.raises(
        CodeModificationFileError,
        match="Target path is not a file",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path="folder",
        )


def test_rejects_empty_repository_path(
    service,
):
    with pytest.raises(
        CodeModificationValidationError,
        match="repository_path is required",
    ):
        service.read_file(
            repository_path="",
            file_path="app.py",
        )


def test_rejects_empty_file_path(
    service,
    repository,
):
    with pytest.raises(
        CodeModificationValidationError,
        match="file_path is required",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path="",
        )


def test_rejects_null_character_in_file_path(
    service,
    repository,
):
    with pytest.raises(
        CodeModificationValidationError,
        match="invalid character",
    ):
        service.read_file(
            repository_path=str(repository),
            file_path="app\x00.py",
        )


def test_rejects_non_string_proposed_content(
    service,
    repository,
):
    with pytest.raises(
        CodeModificationValidationError,
        match="proposed_content must be a string",
    ):
        service.prepare_modification(
            repository_path=str(repository),
            file_path="app.py",
            proposed_content=None,
        )


def test_generate_diff_returns_expected_unified_diff(
    service,
):
    original = (
        "line one\n"
        "line two\n"
    )

    proposed = (
        "line one\n"
        "line changed\n"
    )

    diff = service.generate_diff(
        file_path="example.py",
        original_content=original,
        proposed_content=proposed,
    )

    assert "--- a/example.py" in diff
    assert "+++ b/example.py" in diff
    assert "-line two" in diff
    assert "+line changed" in diff


def test_apply_modification_changes_file(
    service,
    repository,
):
    proposed_content = (
        "def hello():\n"
        "    return 'hello world'\n"
    )

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="app.py",
        proposed_content=proposed_content,
    )

    result = service.apply_modification(proposal)

    assert isinstance(
        result,
        AppliedModification,
    )

    assert result.original_content == (
        "def hello():\n"
        "    return 'hello'\n"
    )

    assert result.applied_content == proposed_content

    actual_content = (
        repository / "app.py"
    ).read_text(encoding="utf-8")

    assert actual_content == proposed_content


def test_apply_modification_preserves_diff(
    service,
    repository,
):
    proposed_content = (
        "def hello():\n"
        "    return 'changed'\n"
    )

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="app.py",
        proposed_content=proposed_content,
    )

    result = service.apply_modification(proposal)

    assert result.diff == proposal.diff
    assert "-    return 'hello'" in result.diff
    assert "+    return 'changed'" in result.diff


def test_apply_modification_detects_concurrent_change(
    service,
    repository,
):
    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="app.py",
        proposed_content=(
            "def hello():\n"
            "    return 'agent change'\n"
        ),
    )

    (
        repository / "app.py"
    ).write_text(
        "def hello():\n"
        "    return 'another developer change'\n",
        encoding="utf-8",
    )

    with pytest.raises(
        CodeModificationConflictError,
        match="Target file changed",
    ):
        service.apply_modification(proposal)

    actual_content = (
        repository / "app.py"
    ).read_text(encoding="utf-8")

    assert "another developer change" in actual_content


def test_rollback_restores_original_content(
    service,
    repository,
):
    original_content = (
        repository / "app.py"
    ).read_text(encoding="utf-8")

    proposed_content = (
        "def hello():\n"
        "    return 'modified'\n"
    )

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="app.py",
        proposed_content=proposed_content,
    )

    applied = service.apply_modification(proposal)

    assert (
        repository / "app.py"
    ).read_text(encoding="utf-8") == proposed_content

    service.rollback_modification(applied)

    restored_content = (
        repository / "app.py"
    ).read_text(encoding="utf-8")

    assert restored_content == original_content


def test_rollback_detects_newer_change(
    service,
    repository,
):
    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="app.py",
        proposed_content=(
            "def hello():\n"
            "    return 'agent change'\n"
        ),
    )

    applied = service.apply_modification(proposal)

    (
        repository / "app.py"
    ).write_text(
        "def hello():\n"
        "    return 'newer change'\n",
        encoding="utf-8",
    )

    with pytest.raises(
        CodeModificationConflictError,
        match="Rollback was not performed",
    ):
        service.rollback_modification(applied)

    actual_content = (
        repository / "app.py"
    ).read_text(encoding="utf-8")

    assert "newer change" in actual_content


def test_apply_identical_content_is_rejected(service, repository):
    from app.services.tools.code_modification_service import ProposedModification

    target = repository / "app.py"
    original = target.read_text(encoding="utf-8")
    proposal = ProposedModification(
        repository_path=str(repository), file_path="app.py",
        original_content=original, proposed_content=original, diff="",
    )
    with pytest.raises(CodeModificationValidationError, match="no changes"):
        service.apply_modification(proposal)
    assert target.read_text(encoding="utf-8") == original


# ---------------------------------------------------------
# New-file modification tests
# ---------------------------------------------------------


def test_prepare_new_file_does_not_create_file(
    service,
    repository,
):
    proposed_content = (
        "def test_hello():\n"
        "    assert True\n"
    )

    result = service.prepare_modification(
        repository_path=str(repository),
        file_path="tests/test_app.py",
        proposed_content=proposed_content,
    )

    assert result.is_new_file is True
    assert result.original_content == ""
    assert result.proposed_content == proposed_content
    assert result.diff != ""
    assert "+def test_hello():" in result.diff

    assert not (
        repository / "tests" / "test_app.py"
    ).exists()


def test_apply_new_file_creates_file(
    service,
    repository,
):
    tests_directory = repository / "tests"
    tests_directory.mkdir()

    proposed_content = (
        "def test_hello():\n"
        "    assert True\n"
    )

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="tests/test_app.py",
        proposed_content=proposed_content,
    )

    result = service.apply_modification(proposal)

    created_file = tests_directory / "test_app.py"

    assert result.is_new_file is True
    assert result.original_content == ""
    assert result.applied_content == proposed_content
    assert created_file.exists()
    assert created_file.read_text(encoding="utf-8") == proposed_content


def test_apply_new_file_detects_existing_file(
    service,
    repository,
):
    tests_directory = repository / "tests"
    tests_directory.mkdir()

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="tests/test_app.py",
        proposed_content="def test_generated():\n    assert True\n",
    )

    target_file = tests_directory / "test_app.py"

    target_file.write_text(
        "existing content\n",
        encoding="utf-8",
    )

    with pytest.raises(
        CodeModificationConflictError,
        match="file already exists",
    ):
        service.apply_modification(proposal)

    assert target_file.read_text(encoding="utf-8") == "existing content\n"


def test_apply_new_file_requires_existing_parent_directory(
    service,
    repository,
):
    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="missing/test_app.py",
        proposed_content="def test_generated():\n    assert True\n",
    )

    with pytest.raises(
        CodeModificationFileError,
        match="parent directory does not exist",
    ):
        service.apply_modification(proposal)

    assert not (
        repository / "missing"
    ).exists()


def test_rollback_deletes_unchanged_new_file(
    service,
    repository,
):
    tests_directory = repository / "tests"
    tests_directory.mkdir()

    proposed_content = (
        "def test_generated():\n"
        "    assert True\n"
    )

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="tests/test_app.py",
        proposed_content=proposed_content,
    )

    applied = service.apply_modification(proposal)

    target_file = tests_directory / "test_app.py"

    assert target_file.exists()

    service.rollback_modification(applied)

    assert not target_file.exists()


def test_rollback_new_file_detects_newer_change(
    service,
    repository,
):
    tests_directory = repository / "tests"
    tests_directory.mkdir()

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="tests/test_app.py",
        proposed_content=(
            "def test_generated():\n"
            "    assert True\n"
        ),
    )

    applied = service.apply_modification(proposal)

    target_file = tests_directory / "test_app.py"

    target_file.write_text(
        "changed by another developer\n",
        encoding="utf-8",
    )

    with pytest.raises(
        CodeModificationConflictError,
        match="Rollback was not performed",
    ):
        service.rollback_modification(applied)

    assert target_file.exists()
    assert target_file.read_text(encoding="utf-8") == (
        "changed by another developer\n"
    )


def test_existing_empty_file_is_not_treated_as_new_file(
    service,
    repository,
):
    target_file = repository / "empty.py"
    target_file.write_text("", encoding="utf-8")

    proposal = service.prepare_modification(
        repository_path=str(repository),
        file_path="empty.py",
        proposed_content="value = 10\n",
    )

    assert proposal.original_content == ""
    assert proposal.is_new_file is False

    applied = service.apply_modification(proposal)

    assert applied.is_new_file is False
    assert target_file.read_text(encoding="utf-8") == "value = 10\n"





def test_diff_without_final_newline():
    service = CodeModificationService()

    diff = service.generate_diff(
        "calculator.py",
        "return a % b",
        "return a % b\n\ndef square(n):\n    return n * n",
    )

    assert "-return a % b\n" in diff
    assert "+return a % b\n" in diff
    assert "+def square(n):\n" in diff
    assert "+    return n * n\n" in diff
    assert diff.count("\\ No newline at end of file\n") == 2


def test_diff_only_final_newline_changed():
    service = CodeModificationService()

    diff = service.generate_diff(
        "example.py",
        "value = 1",
        "value = 1\n",
    )

    assert "-value = 1\n" in diff
    assert "+value = 1\n" in diff
    assert diff.count("\\ No newline at end of file\n") == 1


def test_diff_identical_content_without_newline():
    service = CodeModificationService()

    assert service.generate_diff(
        "example.py",
        "value = 1",
        "value = 1",
    ) == ""
