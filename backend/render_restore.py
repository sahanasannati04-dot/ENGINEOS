"""Recreate one missing public GitHub checkout before Render starts.

Run --plan from backend/ to print a pinned Render start command. Restoration is
opt-in. It never submits an indexing job, changes database rows, or runs code
from the clone. Use this only for a small public repository you control.
"""
import argparse
from collections import Counter
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4


class Refused(Exception):
    """Only static, non-sensitive messages are printed by the CLI."""


def require(ok, message):
    if not ok:
        raise Refused(message)


def git(*args, cwd=None):
    # Do not pass application secrets, user credentials or Git overrides to Git.
    env = {
        k: os.environ[k]
        for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP")
        if k in os.environ
    }
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="https",
               GIT_LFS_SKIP_SMUDGE="1")
    return subprocess.check_output(
        ["git", "-c", "credential.helper=", "-c", "http.followRedirects=false",
         "-c", "core.hooksPath=" + os.devnull, *args],
        cwd=cwd, env=env, timeout=25, stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).decode("utf-8").strip()


def validate(rid, repo, branch, revision, plan=False):
    require(0 < rid <= 2147483647, "Invalid repository ID")
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", repo)
            and not repo.endswith((".git", ".")), "Use owner/repository without .git")
    require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", branch) and
            ".." not in branch and "//" not in branch and not branch.endswith(("/", ".")),
            "Unsupported branch name")
    require(re.fullmatch(r"[0-9a-f]{7,40}" if plan else r"[0-9a-f]{40}", revision),
            "Check the expected Git revision")
    return "https://github.com/" + repo + ".git"


def plan_command(rid, repo, branch, prefix):
    url = validate(rid, repo, branch, prefix, plan=True)
    ref = "refs/heads/" + branch
    tip = git("ls-remote", "--exit-code", "--heads", url, ref).split()
    require(len(tip) == 2 and tip[1] == ref and tip[0].startswith(prefix),
            "Unexpected branch revision. Check the original indexed commit first")
    validate(rid, repo, branch, tip[0])
    # A missing demo checkout must not take down unrelated API functions.
    return ("cd backend && (python render_restore.py "
            f"{rid} {repo} {branch} {tip[0]} || echo 'Workspace restore skipped')"
            " && python render_start.py")


def fetch_clean(url, branch, revision, dest, *, pinned=False):
    if pinned:
        git("init", "--quiet", "--initial-branch", branch, str(dest))
        git("remote", "add", "origin", url, cwd=dest)
        git("fetch", "--quiet", "--depth=1", "--no-tags", "origin", revision, cwd=dest)
        git("update-ref", "refs/heads/" + branch, revision, cwd=dest)
    else:
        git("clone", "--no-checkout", "--no-tags", "--single-branch", "--depth=1",
            "--branch", branch, "--", url, str(dest))
    require(git("rev-parse", "--verify", "HEAD", cwd=dest) == revision,
            "Git revision changed")
    require(git("branch", "--show-current", cwd=dest) == branch and
            git("config", "--local", "--get", "remote.origin.url", cwd=dest) == url,
            "Unexpected branch or origin")
    listing = git("ls-tree", "-r", "-z", "HEAD", cwd=dest).rstrip("\0").split("\0")
    require(len(listing) <= 1000 and
            all(item.startswith(("100644 blob ", "100755 blob ")) for item in listing),
            "Expected a small tree with only regular files")
    git("checkout", "--quiet", "HEAD", "--", ".", cwd=dest)
    require(not git("status", "--porcelain", cwd=dest), "Checkout is not clean")


def record(conn, text, rid, url, branch, lock=False, pinned=False):
    params = {"rid": rid}
    if lock:
        require(conn.execute(text(
            "SELECT pg_try_advisory_xact_lock(731902, :rid)"
        ), params).scalar_one(), "Repository busy")
    row = conn.execute(text(
        "SELECT workspace_id, url, default_branch, status FROM repositories "
        "WHERE id = :rid" + (" FOR UPDATE" if lock and not pinned else "")
    ), params).first()
    require(row is not None and tuple(row[1:]) == (url, branch, "ready"),
            "Expected a ready record with matching URL and branch")
    require(re.fullmatch(r"[0-9a-f]{32}", row[0] or ""), "Invalid workspace ID")
    if not pinned and row[0] != os.getenv("ENGINEOS_VERCEL_WORKSPACE_ID"):
        require(conn.execute(text(
            "SELECT 1 FROM code_modifications WHERE repository_id = :rid "
            "AND (status IS NULL OR status <> 'rolled_back') LIMIT 1"
        ), params).first() is None, "Unresolved modification history. Manual review required")
    return row[0]


def recover_fixture(conn, text, rid, staged, *, python_project=False):
    # Replay only committed, explicitly approved edits in a private staging tree.
    edits = conn.execute(text(
        "SELECT file_path, status, original_content, proposed_content, "
        "applied_content, is_new_file, approved_at, applied_at, rolled_back_at "
        "FROM code_modifications WHERE repository_id = :rid "
        "AND (status IS NULL OR status NOT IN ('prepared', 'rolled_back')) "
        "ORDER BY applied_at, id" + ("" if python_project else " FOR UPDATE")
    ), {"rid": rid})
    for name, status, before, proposed, after, new, approval, applied, rollback in edits:
        if python_project:
            from app.services.sandbox.cloud_python import validate_files
            try:
                validate_files({name: b""}, None)
            except (ValueError, AttributeError):
                raise Refused("Invalid replay path") from None
        else:
            require(name in ("calculator.py", "test_calculator.py") and not new,
                    "Unexpected fixture file")
        require(new is not None
                and status in ("applied", "validated", "validation_failed")
                and approval is not None and applied is not None and rollback is None
                and isinstance(after, str) and 0 < len(after.encode()) <= (262144 if python_project else 65536)
                and after == proposed and isinstance(before, str),
                "Unsupported modification history. Manual review required")
        file = staged / name
        require(file.resolve().is_relative_to(staged.resolve())
                and not any((staged / p).is_symlink() for p in file.relative_to(staged).parents), "Linked parent")
        if new:
            require(not before and not os.path.lexists(file), "Conflicting new file")
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as out:
                out.write(after.encode("utf-8"))
            continue
        require(not file.is_symlink() and file.is_file() and file.stat().st_nlink == 1
                and file.read_text(encoding="utf-8") == before.replace("\r\n", "\n"),
                "Fixture edit does not match previous contents")
        file.write_bytes(after.encode("utf-8"))


def restore(rid, url, branch, revision, engine, text, service, chunk_repository, *, pinned=False):
    with engine.connect() as conn:
        wid = record(conn, text, rid, url, branch, pinned=pinned)
    target = Path(service.get_workspace_path(wid))
    require(target.name == wid, "Unexpected workspace layout")
    if os.path.lexists(target):
        return "Workspace already present. Left untouched"
    target.parent.mkdir(parents=True, exist_ok=True)
    # Same filesystem for a single rename. Only the private staging area is removed.
    with TemporaryDirectory(dir=target.parent, prefix=".restore-") as tmp:
        staged = Path(tmp) / "checkout"
        if pinned:
            fetch_clean(url, branch, revision, staged, pinned=True)
        else:
            fetch_clean(url, branch, revision, staged)
        fields = ("path", "start_line", "end_line", "content")
        with engine.begin() as conn:
            # A caller may already own the row lock during approval. Serialize
            # lazy restores with the same advisory lock as deletion/ingestion.
            require(record(conn, text, rid, url, branch, lock=True, pinned=pinned) == wid,
                    "Workspace ID changed")
            if pinned or wid == os.getenv("ENGINEOS_VERCEL_WORKSPACE_ID"):
                recover_fixture(conn, text, rid, staged, python_project=(
                    pinned or os.getenv("ENGINEOS_PYTHON_CLOUD") == "1"
                ))
            actual = Counter(tuple(getattr(c, key) for key in fields)
                             for c in chunk_repository(str(staged)))
            require(actual, "No indexable code")
            stored = Counter(tuple(r) for r in conn.execute(text(
                "SELECT path, start_line, end_line, content FROM code_chunks "
                "WHERE repository_id = :rid"
            ), {"rid": rid}))
            require(stored == actual, "Checkout differs from the saved code index")
            require(not os.path.lexists(target), "Workspace appeared during recovery")
            staged.rename(target)
    return f"Restored repository {rid} at {revision[:12]} ({sum(actual.values())} chunks)"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true", help="check app imports and the public revision")
    parser.add_argument("rid", type=int)
    parser.add_argument("repo")
    parser.add_argument("branch")
    parser.add_argument("revision")
    args = parser.parse_args()
    try:
        url = validate(args.rid, args.repo, args.branch, args.revision, plan=args.plan)
        require(args.plan or (sys.platform == "linux" and os.getenv("RENDER") == "true"),
                "Restore runs only on Render. Use --plan on your laptop")
        from app.services.repository.workspace_service import RepositoryWorkspaceService
        from app.services.repository_intelligence.chunker import chunk_repository
        service = RepositoryWorkspaceService()
        if args.plan:
            probe = uuid4().hex
            require(Path(service.get_workspace_path(probe)).name == probe,
                    "Unexpected workspace layout")
            print(plan_command(args.rid, args.repo, args.branch, args.revision))
            return 0
        from sqlalchemy import text
        from app.db.session import engine
        print(restore(args.rid, url, args.branch, args.revision, engine, text,
                      service, chunk_repository), flush=True)
        return 0
    except Refused as exc:
        print("Restore check stopped -", exc, file=sys.stderr)
    except subprocess.CalledProcessError as exc:
        print("Git failed with exit code", exc.returncode,
              "- check GitHub access, repository and branch", file=sys.stderr)
    except Exception as exc:
        print("Restore check failed -", type(exc).__name__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
