
import os
import stat
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager

from app.services.sandbox.sandbox_service import (
    SandboxExecutionError,
)


class RepositorySnapshotService:

    MAX_FILE_SIZE = 10 * 1024 * 1024
    MAX_TOTAL_SIZE = 200 * 1024 * 1024
    MAX_FILES = 10000
    MAX_ENTRIES = 30000

    EXCLUDED_DIRECTORIES = {
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".next",
        ".ssh",
        ".aws",
        ".azure",
        ".gnupg",
        ".idea",
        "dist",
        "build",
        "secrets",
        "credentials",
    }

    EXCLUDED_FILES = {
        ".env",
        ".envrc",
        ".git",
        ".gitconfig",
        ".git-credentials",
        ".netrc",
        ".npmrc",
        ".pypirc",
        "credentials.json",
        "secrets.json",
        "service-account.json",
        "id_rsa",
        "id_ed25519",
        "id_dsa",
        "id_ecdsa",
        "database.sqlite3",
        "db.sqlite3",
    }

    EXCLUDED_EXTENSIONS = {
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".jks",
        ".keystore",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".pyc",
        ".pyo",
    }

    @staticmethod
    def _is_unsafe_link(path: Path) -> bool:

        info = path.lstat()

        if stat.S_ISLNK(info.st_mode):
            return True

        attributes = getattr(
            info,
            "st_file_attributes",
            0,
        )

        reparse_point = getattr(
            stat,
            "FILE_ATTRIBUTE_REPARSE_POINT",
            0x400,
        )

        return bool(attributes & reparse_point)

    def _excluded(self, path: Path) -> bool:

        name = path.name.lower()

        return (
            name in self.EXCLUDED_DIRECTORIES
            or name in self.EXCLUDED_FILES
            or name.startswith(".env.")
            or name.startswith("credentials.")
            or name.startswith("secrets.")
            or path.suffix.lower()
            in self.EXCLUDED_EXTENSIONS
        )

    @staticmethod
    def _raise_walk_error(error):
        raise error

    def _copy_workspace(
        self,
        source: Path,
        destination: Path,
    ) -> None:

        total_size = 0
        file_count = 0
        entry_count = 0

        for current, directories, files in os.walk(
            source,
            topdown=True,
            followlinks=False,
            onerror=self._raise_walk_error,
        ):

            current_path = Path(current)

            entry_count += len(directories) + len(files)

            if entry_count > self.MAX_ENTRIES:
                raise SandboxExecutionError(
                    "Repository exceeds snapshot entry limit."
                )

            directories[:] = [
                name
                for name in directories
                if not self._excluded(current_path / name)
                and not self._is_unsafe_link(
                    current_path / name
                )
            ]

            relative_directory = (
                current_path.relative_to(source)
            )

            target_directory = (
                destination / relative_directory
            )

            target_directory.mkdir(
                parents=True,
                exist_ok=True,
            )

            for name in files:

                source_file = current_path / name

                if self._excluded(source_file):
                    continue

                if self._is_unsafe_link(source_file):
                    continue

                info = source_file.lstat()

                if not stat.S_ISREG(info.st_mode):
                    continue

                if info.st_nlink > 1:
                    continue

                if info.st_size > self.MAX_FILE_SIZE:
                    raise SandboxExecutionError(
                        "Repository contains an oversized file."
                    )

                file_count += 1

                if file_count > self.MAX_FILES:
                    raise SandboxExecutionError(
                        "Repository exceeds snapshot file limit."
                    )

                target_file = target_directory / name

                copied_size = 0

                with source_file.open("rb") as reader:
                    with target_file.open("xb") as writer:

                        while True:

                            chunk = reader.read(65536)

                            if not chunk:
                                break

                            copied_size += len(chunk)
                            total_size += len(chunk)

                            if (
                                copied_size > self.MAX_FILE_SIZE
                                or total_size > self.MAX_TOTAL_SIZE
                            ):
                                raise SandboxExecutionError(
                                    "Snapshot size limit exceeded."
                                )

                            writer.write(chunk)

                target_file.chmod(0o644)

    @contextmanager
    def create_snapshot(
        self,
        workspace_path: str,
    ):

        if not workspace_path.strip():
            raise SandboxExecutionError(
                "Workspace path cannot be empty."
            )

        source = Path(workspace_path)

        if not source.exists() or not source.is_dir():
            raise SandboxExecutionError(
                "Repository workspace does not exist."
            )

        if self._is_unsafe_link(source):
            raise SandboxExecutionError(
                "Linked workspaces are not permitted."
            )

        source = source.resolve()

        with TemporaryDirectory(
            prefix="engineos-snapshot-"
        ) as temporary_path:

            destination = Path(
                temporary_path
            ) / "workspace"

            destination.mkdir()

            try:
                self._copy_workspace(
                    source,
                    destination,
                )

            except OSError as exc:
                raise SandboxExecutionError(
                    "Unable to create repository snapshot."
                ) from exc

            yield destination
