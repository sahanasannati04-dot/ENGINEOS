
import pytest

from app.services.security.security_scanner import (
    RepositorySecurityScanner,
)
from app.services.sandbox.sandbox_service import (
    SandboxExecutionError,
)


@pytest.mark.parametrize(
    "source,rule_id",
    [
        (
            'password = "example-password"',
            "SEC001",
        ),
        (
            "eval(user_input)",
            "SEC002",
        ),
        (
            "subprocess.run(command, shell=True)",
            "SEC003",
        ),
        (
            "requests.get(url, verify=False)",
            "SEC004",
        ),
        (
            "hashlib.md5(data)",
            "SEC005",
        ),
        (
            "pickle.loads(data)",
            "SEC006",
        ),
        (
            "element.innerHTML = userInput",
            "SEC007",
        ),
        (
            "DEBUG = True",
            "SEC008",
        ),
    ],
)
def test_detects_security_patterns(
    tmp_path,
    source,
    rule_id,
):

    (tmp_path / "app.py").write_text(
        source,
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["status"] == "completed"

    assert result["requires_review"] is True

    assert any(
        finding["rule_id"] == rule_id
        for finding in result["findings"]
    )


def test_clean_repository(tmp_path):

    (tmp_path / "app.py").write_text(
        "def add(a, b):\n    return a + b\n",
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["scanned_files"] == 1
    assert result["total_findings"] == 0
    assert result["requires_review"] is False


def test_credentials_are_not_exposed(tmp_path):

    secret = "example-sensitive-password"

    (tmp_path / "app.py").write_text(
        f'password = "{secret}"',
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["total_findings"] == 1
    assert secret not in str(result)


def test_reports_file_and_line_number(tmp_path):

    directory = tmp_path / "src"
    directory.mkdir()

    (directory / "app.py").write_text(
        "\n\nDEBUG = True\n",
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    finding = result["findings"][0]

    assert finding["file_path"] == "src/app.py"
    assert finding["line_number"] == 3
    assert finding["severity"] == "medium"


def test_excluded_directories_are_not_scanned(
    tmp_path,
):

    directory = tmp_path / "node_modules"
    directory.mkdir()

    (directory / "unsafe.js").write_text(
        "eval(input)",
        encoding="utf-8",
    )

    (tmp_path / "app.py").write_text(
        "value = 1",
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["scanned_files"] == 1
    assert result["total_findings"] == 0


def test_findings_limit(tmp_path):

    (tmp_path / "app.py").write_text(
        "eval(user_input)\n" * 20,
        encoding="utf-8",
    )

    scanner = RepositorySecurityScanner()
    scanner.MAX_FINDINGS = 5

    result = scanner.scan(str(tmp_path))

    assert result["total_findings"] == 5
    assert result["truncated"] is True
    assert result["status"] == "partial"
    assert result["requires_review"] is True


def test_oversized_source_is_reported(tmp_path):

    (tmp_path / "app.py").write_text(
        "x" * 1000,
        encoding="utf-8",
    )

    scanner = RepositorySecurityScanner()
    scanner.MAX_SOURCE_SIZE = 100

    result = scanner.scan(str(tmp_path))

    assert result["skipped_files"] == 1
    assert result["status"] == "partial"
    assert result["requires_review"] is True


def test_empty_repository_requires_review(tmp_path):

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["scanned_files"] == 0
    assert result["requires_review"] is True


def test_invalid_encoding_is_reported(tmp_path):

    (tmp_path / "app.py").write_bytes(
        b"\xff\xfe\xff"
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["skipped_files"] == 1
    assert result["status"] == "partial"


def test_severity_counts(tmp_path):

    (tmp_path / "app.py").write_text(
        "eval(user_input)\nDEBUG = True\n",
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["severity_counts"]["high"] == 1
    assert result["severity_counts"]["medium"] == 1
    assert result["severity_counts"]["low"] == 0


def test_missing_workspace(tmp_path):

    with pytest.raises(SandboxExecutionError):

        RepositorySecurityScanner().scan(
            str(tmp_path / "missing")
        )


def test_repository_code_is_not_executed(tmp_path):

    (tmp_path / "app.py").write_text(
        "raise RuntimeError('Must not execute')",
        encoding="utf-8",
    )

    result = RepositorySecurityScanner().scan(
        str(tmp_path)
    )

    assert result["status"] == "completed"
    assert result["scanned_files"] == 1
