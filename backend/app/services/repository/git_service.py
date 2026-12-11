import os
import stat
import shutil
import subprocess
import uuid
import re

from app.services.repository.url_security import (
    validate_repository_url,
)
from pathlib import Path


class GitRepositoryError(Exception):
    """Raised when a Git repository operation fails."""


class GitRepositoryService:
    """
    Service responsible for Git repository operations.
    """

    def __init__(
        self,
        workspace_root: str = "workspace",
    ):
        self.workspace_root = Path(workspace_root)

    def get_repository_path(
        self,
        workspace_id: str,
    ) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", workspace_id):
            raise GitRepositoryError("Invalid workspace identifier.")

        path = self.workspace_root / workspace_id

        if path.is_symlink() or path.is_junction():
            raise GitRepositoryError("Unsafe workspace path.")

        if not path.resolve().is_relative_to(
            self.workspace_root.resolve()
        ):
            raise GitRepositoryError("Workspace boundary violation.")

        return path

    def clone_repository(
        self,
        repository_url: str,
        branch: str = "main",
        timeout: int = 300,
    ) -> tuple[str, Path]:
        try:
            validate_repository_url(repository_url)
        except ValueError as exc:
            raise GitRepositoryError(str(exc)) from exc

        if not branch or branch.startswith("-"):
            raise GitRepositoryError("Invalid repository branch.")

        workspace_id = uuid.uuid4().hex
        repository_path = self.get_repository_path(
            workspace_id
        )

        self.workspace_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        env = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("GIT_")
        }

        env.update({
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "https",
        })

        command = [
            "git",
            "-c", "http.followRedirects=false",
            "-c", "http.sslVerify=true",
            "-c", "credential.helper=",
            "clone",
            "--branch",
            branch,
            "--single-branch",
            "--depth",
            "1",
            "--",
            repository_url,
            str(repository_path),
        ]

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
                env=env,
            )

        except subprocess.TimeoutExpired as exc:
            # A timed-out clone can leave a partially created
            # workspace behind. Always remove it.
            if repository_path.exists():
                self._remove_workspace(
                    repository_path
                )

            raise GitRepositoryError(
                "Git clone operation timed out."
            ) from exc

        if result.returncode != 0:
            if repository_path.exists():
                self._remove_workspace(
                    repository_path
                )

            error_message = result.stderr.strip()

            if not error_message:
                error_message = (
                    "Git clone exited with a non-zero status."
                )

            raise GitRepositoryError(
                "Git clone failed. Verify the repository "
                "URL, branch and network connectivity."
            )

        if not self.verify_repository(repository_path):
            if repository_path.exists():
                self._remove_workspace(repository_path)

            raise GitRepositoryError(
                "Cloned repository failed boundary validation."
            )

        return workspace_id, repository_path

    def verify_repository(self, repository_path: Path) -> bool:
        try:
            root = repository_path.resolve()
            git_path = repository_path / ".git"

            if (
                not repository_path.is_dir()
                or repository_path.is_symlink()
                or repository_path.is_junction()
                or not git_path.is_dir()
                or git_path.is_symlink()
                or git_path.is_junction()
            ):
                return False

            env = {
                key: value
                for key, value in os.environ.items()
                if not key.upper().startswith("GIT_")
            }

            def git_value(*args):
                return subprocess.check_output(
                    ["git", "-C", str(root), *args],
                    text=True,
                    timeout=15,
                    env=env,
                    stderr=subprocess.DEVNULL,
                ).strip()

            actual_root = Path(
                git_value("rev-parse", "--show-toplevel")
            ).resolve()

            if actual_root != root:
                return False

            actual_git = Path(
                git_value("rev-parse", "--absolute-git-dir")
            ).resolve()

            if actual_git != git_path.resolve():
                return False

            git_value("rev-parse", "--verify", "HEAD")

            return bool(git_value("ls-files"))

        except (
            OSError,
            ValueError,
            subprocess.SubprocessError,
        ):
            return False


    def _remove_workspace(
        self,
        repository_path: Path,
    ) -> None:
        def retry_readonly(function, path, error):
            if os.name != "nt" or not isinstance(error, PermissionError):
                raise error

            target = Path(path)

            if target.is_symlink() or target.is_junction():
                raise error

            if not target.resolve().is_relative_to(
                repository_path.resolve()
            ):
                raise error

            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            function(path)

        shutil.rmtree(
            repository_path,
            onexc=retry_readonly,
        )