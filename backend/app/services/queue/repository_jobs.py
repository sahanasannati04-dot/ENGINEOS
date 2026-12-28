import asyncio
import os
from sqlalchemy import text
from app.db.session import engine
import re
import subprocess

from app.db.session import SessionLocal
from app.models.repository import Repository
from app.services.repository.repository_service import RepositoryService
from app.services.repository.workspace_service import RepositoryWorkspaceService
from app.services.repository_intelligence.chunk_ingestion import (
    ingest_repository_chunks,
)


repository_service = RepositoryService()
workspace_service = RepositoryWorkspaceService()


def _ingest_repository_sync(
    ctx,
    repository_id: int,
) -> dict:
    db = SessionLocal()
    workspace_id = None
    claimed = False
    reused = False
    clone_completed = False

    try:
        repository = db.get(
            Repository,
            repository_id,
            with_for_update=True,
        )

        if not repository:
            raise ValueError(
                f"Repository {repository_id} not found."
            )

        if ctx.get("recovery_lock_acquired") and repository.status in {
            "cloning", "connected", "analyzing"
        }:
            repository_service.mark_failed(repository)

        if repository.status not in {"pending", "failed"}:
            return {
                "repository_id": repository_id,
                "status": repository.status,
                "skipped": True,
            }

        workspace_id = repository.workspace_id
        reused = workspace_id is not None

        repository_service.mark_cloning(repository)
        db.commit()
        claimed = True

        if reused:
            if not re.fullmatch(r"[0-9a-f]{32}", workspace_id):
                raise ValueError("Invalid retained workspace ID.")

            repository_path = workspace_service.get_workspace_path(
                workspace_id
            )

            if not repository_path.exists():
                reused = False
                workspace_id = None
            else:
                git_path = repository_path / ".git"

                if (
                    repository_path.is_symlink()
                    or git_path.is_symlink()
                    or repository_path.is_junction()
                    or git_path.is_junction()
                ):
                    raise ValueError("Unsafe retained workspace.")

                if not git_path.is_dir():
                    raise ValueError("Invalid retained Git workspace.")

                def git_value(*args):
                    git_env = {
                        key: value
                        for key, value in os.environ.items()
                        if not key.upper().startswith("GIT_")
                    }

                    return subprocess.check_output(
                        [
                            "git",
                            "-C",
                            str(repository_path.resolve()),
                            *args,
                        ],
                        text=True,
                        timeout=15,
                        env=git_env,
                    ).strip()

                from pathlib import Path

                actual_root = Path(
                    git_value("rev-parse", "--show-toplevel")
                ).resolve()

                if actual_root != repository_path.resolve():
                    raise ValueError(
                        "Git workspace boundary mismatch."
                    )

                actual_git_dir = Path(
                    git_value("rev-parse", "--absolute-git-dir")
                ).resolve()

                if actual_git_dir != git_path.resolve():
                    raise ValueError(
                        "Git metadata boundary mismatch."
                    )

                git_value("rev-parse", "--verify", "HEAD")

                if git_value(
                    "config", "--local", "--get", "remote.origin.url"
                ) != repository.url:
                    raise ValueError("Retained workspace origin mismatch.")

                if git_value(
                    "branch", "--show-current"
                ) != repository.default_branch:
                    raise ValueError("Retained workspace branch mismatch.")

                if git_value("status", "--porcelain"):
                    raise ValueError(
                        "Retained workspace has local changes "
                        "or an incomplete checkout."
                    )

                if not git_value("ls-files"):
                    raise ValueError(
                        "Retained workspace has no tracked files."
                    )

        if not reused:
            workspace_id, repository_path = (
                workspace_service.clone_repository(
                    repository_url=repository.url,
                    branch=repository.default_branch,
                )
            )

        clone_completed = True

        repository.workspace_id = workspace_id
        repository_service.mark_connected(repository)
        db.commit()

        repository_service.mark_analyzing(repository)
        db.commit()

        ingestion_result = ingest_repository_chunks(
            db=db,
            repository_id=repository.id,
            repository_path=str(repository_path),
        )

        if ingestion_result["chunks_created"] <= 0:
            raise ValueError(
                "No indexable code chunks were created."
            )

        from app.services.repository import revisions
        if revisions.enabled():
            revisions.remember(repository, repository_path)
        repository_service.mark_ready(repository)
        db.commit()

        return {
            "repository_id": repository.id,
            "workspace_id": workspace_id,
            "status": repository.status,
            "chunks_created": ingestion_result[
                "chunks_created"
            ],
        }

    except Exception:
        db.rollback()

        if not claimed:
            raise

        workspace_cleaned = workspace_id is None

        if (
            workspace_id is not None
            and not reused
            and not clone_completed
        ):
            try:
                workspace_service.delete_workspace(workspace_id)

                # Verify that the workspace is actually absent.
                workspace_cleaned = not workspace_service.workspace_exists(
                    workspace_id
                )

            except Exception:
                # Preserve the workspace reference if cleanup fails.
                workspace_cleaned = False

        try:
            repository = db.get(
                Repository,
                repository_id,
            )

            if repository:
                if workspace_cleaned:
                    repository.workspace_id = None

                repository_service.mark_failed(repository)
                db.commit()

        except Exception:
            db.rollback()

        raise

    finally:
        db.close()


def _run_locked_ingestion(ctx, repository_id):
    # Session-level PostgreSQL lock remains held across commits.
    with engine.connect() as connection:
        acquired = connection.execute(
            text("SELECT pg_try_advisory_lock(731902, :repository_id)"),
            {"repository_id": repository_id},
        ).scalar_one()

        connection.commit()

        if not acquired:
            return {
                "repository_id": repository_id,
                "status": "busy",
                "skipped": True,
            }

        try:
            return _ingest_repository_sync(
                {**ctx, "recovery_lock_acquired": True},
                repository_id,
            )
        finally:
            try:
                connection.execute(
                    text("SELECT pg_advisory_unlock(731902, :repository_id)"),
                    {"repository_id": repository_id},
                )
                connection.commit()
            except BaseException:
                connection.invalidate()
                raise


async def ingest_repository_job(ctx, repository_id):
    task = asyncio.create_task(
        asyncio.to_thread(
            _run_locked_ingestion,
            ctx,
            repository_id,
        )
    )

    try:
        return await asyncio.shield(task)

    except asyncio.CancelledError:
        # Do not release the async job while its thread
        # is still modifying the repository.
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:
                break

        if task.done() and not task.cancelled():
            task.exception()

        raise
