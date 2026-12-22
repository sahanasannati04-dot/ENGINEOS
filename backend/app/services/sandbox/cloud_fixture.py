"""Opt-in, restricted Vercel runner for the ENGINEOS calculator fixture.

The bridge uses the Vercel deployment identity. Direct SDK use remains optional.
"""
import io
import os
from pathlib import Path
import re

from app.services.sandbox.sandbox_service import (
    SandboxConfigurationError, SandboxExecutionError, SandboxResult,
)


class _Output(io.BytesIO):
    def write(self, data):
        super().write(data[:max(0, 32768 - self.tell())])
        return len(data)


def _expected_path(wid):
    from app.services.repository.workspace_service import RepositoryWorkspaceService
    return Path(RepositoryWorkspaceService().get_workspace_path(wid))


class CloudFixture:
    @staticmethod
    def check_workspace(workspace_path, wid):
        if not re.fullmatch("[0-9a-f]{32}", wid):
            raise SandboxConfigurationError("Invalid cloud workspace ID.")
        path = Path(workspace_path)
        expected = _expected_path(wid)
        if (expected.name != wid or expected.is_symlink() or path.is_symlink()
                or path.resolve(strict=True) != expected.resolve(strict=True)):
            raise SandboxConfigurationError("Workspace outside cloud scope.")

    def execute(self, command, workspace_path):
        if command not in (["python", "-m", "pytest"],
                           ["python", "-m", "pytest", "test_calculator.py"]):
            raise SandboxConfigurationError("Unsupported fixture command.")
        root = Path(workspace_path)
        names = {"calculator.py", "test_calculator.py"}
        if {p.name for p in root.iterdir()} - names - {"README.md", ".gitignore", "LICENSE"}:
            raise SandboxConfigurationError("Unexpected fixture contents.")
        data = {}
        for name in sorted(names):
            path = root / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
                    or not 0 < path.stat().st_size <= 65536):
                raise SandboxExecutionError("Invalid fixture file.")
            data[name] = path.read_bytes()
        key = os.environ.get("ENGINEOS_VALIDATION_KEY")
        if key is not None:
            from app.services.sandbox import cloud_bridge
            return cloud_bridge.execute(data, key)
        if not all(os.getenv(key, "").strip() for key in (
                "VERCEL_TOKEN", "VERCEL_PROJECT_ID", "VERCEL_TEAM_ID")):
            raise SandboxConfigurationError("Missing cloud sandbox credentials.")
        try:
            return self._run(data)
        except Exception:
            raise SandboxExecutionError("Cloud test infrastructure unavailable.") from None

    @staticmethod
    def _run(data):
        from vercel.sandbox import sync as sdk
        policy = sdk.NetworkPolicy.custom(
            allow={"pypi.org": (), "files.pythonhosted.org": ()})
        python = "/tmp/testenv/bin/python"
        with sdk.create_sandbox(
            image="vercel/sandbox/python:3.14", execution_time_limit=90,
            persistent=False, destroy=True, network_policy=policy,
        ) as box:
            box.run_command("python3", ["-m", "venv", "/tmp/testenv"], check=True)
            box.run_command(python, [
                "-m", "pip", "install", "--disable-pip-version-check",
                "--only-binary=:all:", "-q", "pytest==8.4.2",
            ], check=True)
            box.run_command("mkdir", ["/tmp/fixture"], check=True)
            box.update_network_policy(sdk.NetworkPolicy.deny_all())
            for name, content in data.items():
                box.fs.write_bytes("/tmp/fixture/" + name, content)
            out, err = _Output(), _Output()
            result = box.run_command(
                "timeout", ["-k", "2s", "30s", python, "-m", "pytest",
                            "-q", "test_calculator.py"],
                cwd="/tmp/fixture", kill_after=36, stdout=out, stderr=err,
                check=False,
            )
            code = result.returncode
            if code not in (0, 1, 2, 3, 4, 5, 124):
                raise SandboxExecutionError("Unexpected sandbox exit.")
            return SandboxResult(
                exit_code=code, stdout=out.getvalue().decode(errors="replace"),
                stderr=err.getvalue().decode(errors="replace"), timed_out=code == 124,
            )
