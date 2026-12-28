"""Bounded Python-only uploads from the filtered repository snapshot."""
import os
from pathlib import Path
import re
import time

from app.services.sandbox import cloud_bridge
from app.services.sandbox.cloud_fixture import CloudFixture
from app.services.sandbox.sandbox_service import SandboxConfigurationError


def validate_files(files, target):
    if not 1 <= len(files) <= 100 or sum(map(len, files.values())) > 1_048_576:
        raise ValueError("Cloud validation accepts 1–100 Python files up to 1 MiB total.")
    for name, content in files.items():
        parts = name.split("/")
        if (len(name) > 200 or len(parts) > 12 or not name.endswith(".py")
                or len(content) > 262144 or b"\0" in content
                or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}", p)
                       or p.lower().split(".")[0] in {"credentials", "secrets", "private_key"}
                       for p in parts)):
            raise ValueError("Unsupported Python source path or size.")
    if target is not None:
        if not isinstance(target, str) or len(target) > 400:
            raise ValueError("Invalid test target.")
        path, *nodes = target.split("::")
        directory = not nodes and any(n.startswith(path + "/") for n in files)
        if ((path not in files and not directory)
                or any(not re.fullmatch(r"[a-zA-Z_]\w*", node) for node in nodes)):
            raise ValueError("Unknown test target.")


def reserve_run(wid):
    from app.services.repository.revisions import client

    with client() as redis:
        hour = int(time.time() // 3600)
        for scope, maximum in ((wid, 12), ("total", 36)):
            key = f"engineos:python:limit:{scope}:{hour}"
            with redis.pipeline(transaction=False) as pipe:
                count, _ = pipe.incr(key).expire(key, 7200).execute()
            if count > maximum:
                raise SandboxConfigurationError("Cloud test quota reached for this hour.")


class CloudPython:
    @staticmethod
    def check_workspace(workspace_path, wid):
        from sqlalchemy import select
        from app.db.session import SessionLocal
        from app.models.repository import Repository

        CloudFixture.check_workspace(workspace_path, wid)
        with SessionLocal() as db:
            if db.scalar(select(Repository.id).where(
                Repository.workspace_id == wid, Repository.status == "ready"
            )) is None:
                raise SandboxConfigurationError("Repository must be ready.")
        reserve_run(wid)

    def execute(self, command, workspace_path):
        if command[:3] != ["python", "-m", "pytest"] or len(command) not in (3, 4):
            raise SandboxConfigurationError("Only pytest is supported.")
        target = command[3] if len(command) == 4 else None
        root = Path(workspace_path)
        files = {}
        size = 0
        for path in root.rglob("*.py"):
            if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
                    or not path.resolve().is_relative_to(root.resolve())):
                raise SandboxConfigurationError("Unsafe Python source path.")
            size += path.stat().st_size
            if len(files) >= 100 or size > 1_048_576:
                raise SandboxConfigurationError("Cloud test snapshot too large.")
            files[path.relative_to(root).as_posix()] = path.read_bytes()
        try:
            validate_files(files, target)
        except ValueError as exc:
            raise SandboxConfigurationError(str(exc)) from None
        return cloud_bridge.execute(files, os.getenv("ENGINEOS_VALIDATION_KEY", ""),
                                    target=target, multi=True)
