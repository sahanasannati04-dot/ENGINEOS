
from pathlib import Path

import pytest

from app.services.sandbox.snapshot_service import (
    RepositorySnapshotService,
)
from app.services.sandbox.sandbox_service import (
    SandboxExecutionError,
)


def test_snapshot_copies_source_files(tmp_path):

    source = tmp_path / "repository"
    source.mkdir()

    (source / "app.py").write_text(
        "value = 10",
        encoding="utf-8",
    )

    service = RepositorySnapshotService()

    with service.create_snapshot(str(source)) as snapshot:

        assert snapshot != source

        assert (snapshot / "app.py").read_text(
            encoding="utf-8"
        ) == "value = 10"


def test_snapshot_excludes_sensitive_files(tmp_path):

    names = [
        ".env",
        ".env.production",
        ".ENV.LOCAL",
        "private.pem",
        "private.key",
        "credentials.json",
        "secrets.json",
        ".git-credentials",
        "db.sqlite3",
        ".npmrc",
    ]

    for name in names:

        (tmp_path / name).write_text(
            "dummy-secret",
            encoding="utf-8",
        )

    (tmp_path / "app.py").write_text(
        "print('hello')",
        encoding="utf-8",
    )

    service = RepositorySnapshotService()

    with service.create_snapshot(str(tmp_path)) as snapshot:

        for name in names:
            assert not (snapshot / name).exists()

        assert (snapshot / "app.py").exists()


def test_snapshot_excludes_directories(tmp_path):

    for name in [".git", ".venv", "node_modules", ".ssh"]:

        directory = tmp_path / name
        directory.mkdir()

        (directory / "example.txt").write_text(
            "excluded",
            encoding="utf-8",
        )

    service = RepositorySnapshotService()

    with service.create_snapshot(str(tmp_path)) as snapshot:

        assert list(snapshot.iterdir()) == []


def test_snapshot_preserves_nested_files(tmp_path):

    directory = tmp_path / "tests"
    directory.mkdir()

    (directory / "test_example.py").write_text(
        "def test_example(): assert True",
        encoding="utf-8",
    )

    service = RepositorySnapshotService()

    with service.create_snapshot(str(tmp_path)) as snapshot:

        assert (
            snapshot / "tests" / "test_example.py"
        ).is_file()


def test_snapshot_cleanup(tmp_path):

    service = RepositorySnapshotService()

    with service.create_snapshot(str(tmp_path)) as snapshot:

        snapshot_path = Path(snapshot)

        assert snapshot_path.exists()

    assert not snapshot_path.exists()


def test_snapshot_cleanup_after_exception(tmp_path):

    service = RepositorySnapshotService()

    with pytest.raises(RuntimeError):

        with service.create_snapshot(
            str(tmp_path)
        ) as snapshot:

            snapshot_path = Path(snapshot)

            raise RuntimeError("Test failure")

    assert not snapshot_path.exists()


def test_snapshot_rejects_missing_workspace(tmp_path):

    service = RepositorySnapshotService()

    with pytest.raises(
        SandboxExecutionError,
        match="does not exist",
    ):

        with service.create_snapshot(
            str(tmp_path / "missing")
        ):
            pass


def test_snapshot_rejects_oversized_file(tmp_path):

    service = RepositorySnapshotService()
    service.MAX_FILE_SIZE = 10

    (tmp_path / "large.txt").write_bytes(
        b"x" * 20
    )

    with pytest.raises(
        SandboxExecutionError,
        match="oversized",
    ):

        with service.create_snapshot(str(tmp_path)):
            pass


def test_snapshot_rejects_excessive_total_size(tmp_path):

    service = RepositorySnapshotService()
    service.MAX_TOTAL_SIZE = 15

    (tmp_path / "first.txt").write_bytes(b"x" * 10)
    (tmp_path / "second.txt").write_bytes(b"x" * 10)

    with pytest.raises(
        SandboxExecutionError,
        match="size limit",
    ):

        with service.create_snapshot(str(tmp_path)):
            pass


def test_snapshot_rejects_excessive_file_count(tmp_path):

    service = RepositorySnapshotService()
    service.MAX_FILES = 1

    (tmp_path / "first.py").touch()
    (tmp_path / "second.py").touch()

    with pytest.raises(
        SandboxExecutionError,
        match="file limit",
    ):

        with service.create_snapshot(str(tmp_path)):
            pass


def test_snapshot_excludes_symlinks(tmp_path):

    source = tmp_path / "repository"
    source.mkdir()

    outside = tmp_path / "outside.txt"

    outside.write_text(
        "private content",
        encoding="utf-8",
    )

    link = source / "linked.txt"

    try:
        link.symlink_to(outside)

    except OSError:
        pytest.skip(
            "Symlink creation unavailable on this system."
        )

    service = RepositorySnapshotService()

    with service.create_snapshot(str(source)) as snapshot:

        assert not (snapshot / "linked.txt").exists()
