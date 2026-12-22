"""Offline tests. All repositories and database rows are temporary."""
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
import render_restore as rr

RID = 2
WID = "b" * 32
OWNER = "demo/sample"
URL = f"https://github.com/{OWNER}.git"
SHA = "1a" * 20
CONTENT = "def add(x, y): return x + y"


def test_plan(monkeypatch):
    monkeypatch.setattr(rr, "git", lambda *a: SHA + "\trefs/heads/main")
    cmd = rr.plan_command(RID, OWNER, "main", SHA[:7])
    assert SHA in cmd and cmd.endswith("&& python render_start.py")
    with pytest.raises(rr.Refused):
        rr.plan_command(RID, OWNER, "main", "0000000")


@pytest.mark.parametrize("repo,branch,commit", [
    ("example.com:8000/test", "main", SHA), ("demo/../test", "main", SHA),
    (OWNER, "main;id", SHA), (OWNER, "--help", SHA), (OWNER, "main", SHA[:7]),
])
def test_invalid_targets(repo, branch, commit):
    with pytest.raises(rr.Refused):
        rr.validate(RID, repo, branch, commit)


@pytest.fixture
def case(tmp_path, monkeypatch):
    engine = sa.create_engine("sqlite://")
    busy = [False]

    @sa.event.listens_for(engine, "before_cursor_execute", retval=True)
    def for_sqlite(conn, cursor, stmt, args, ctx, many):
        if stmt.startswith("SELECT pg_try_advisory_xact_lock"):
            return ("SELECT 0" if busy[0] else "SELECT 1"), ()
        return stmt.removesuffix(" FOR UPDATE"), args

    def execute(sql, **values):
        with engine.begin() as db:
            db.execute(sa.text(sql), values)

    execute("CREATE TABLE repositories (id,workspace_id,url,default_branch,status)")
    execute("CREATE TABLE code_modifications (repository_id, status)")
    execute("CREATE TABLE code_chunks (repository_id,path,start_line,end_line,content)")
    execute("INSERT INTO repositories VALUES (2,:wid,:url,'main','ready')", wid=WID, url=URL)
    execute("INSERT INTO code_chunks VALUES (2,'calculator.py',1,1,:src)", src=CONTENT)
    service = SimpleNamespace(get_workspace_path=lambda wid: tmp_path / wid)

    def clone(url, branch, sha, dest):
        assert (url, branch, sha) == (URL, "main", SHA)
        dest.mkdir()
        (dest / "calculator.py").write_text(CONTENT, encoding="utf-8")

    def chunks(path):
        return [SimpleNamespace(path="calculator.py", start_line=1, end_line=1,
                                content=(Path(path) / "calculator.py").read_text())]

    monkeypatch.setattr(rr, "fetch_clean", clone)
    run = lambda: rr.restore(RID, URL, "main", SHA, engine, sa.text, service, chunks)
    yield SimpleNamespace(sql=execute, target=tmp_path / WID, run=run, busy=busy)
    engine.dispose()


def test_recreate_then_leave_local_edit_alone(case):
    assert "Restored repository 2" in case.run()
    source = case.target / "calculator.py"
    assert source.read_text() == CONTENT
    source.write_text("local edit")
    assert "untouched" in case.run()
    assert source.read_text() == "local edit"


@pytest.mark.parametrize("change", [
    "UPDATE repositories SET status='pending'",
    "UPDATE repositories SET workspace_id='../escape'",
    "UPDATE repositories SET url='https://example.invalid'",
    "UPDATE repositories SET default_branch='dev'",
    "INSERT INTO code_modifications VALUES(2,'applied')",
    "DELETE FROM code_chunks",
    "UPDATE code_chunks SET content='different'",
])
def test_refuses_mismatch(case, change):
    case.sql(change)
    with pytest.raises(rr.Refused):
        case.run()
    assert not list(case.target.parent.iterdir())


def test_race(case, monkeypatch):
    original = rr.fetch_clean

    def race(*args):
        original(*args)
        case.sql("UPDATE repositories SET workspace_id=:wid", wid="c" * 32)

    monkeypatch.setattr(rr, "fetch_clean", race)
    with pytest.raises(rr.Refused):
        case.run()
    assert not case.target.exists()


def test_busy(case):
    case.busy[0] = True
    with pytest.raises(rr.Refused):
        case.run()
    assert not case.target.exists()


def test_remote_failure(case, monkeypatch):
    def fail(*args):
        raise subprocess.TimeoutExpired("git", 25)

    monkeypatch.setattr(rr, "fetch_clean", fail)
    with pytest.raises(subprocess.TimeoutExpired):
        case.run()
    assert not list(case.target.parent.iterdir())


def test_live_git_with_local_fixture(tmp_path, monkeypatch):
    source = tmp_path / "git source"
    rr.git("init", "--quiet", "--initial-branch=main", str(source))
    (source / "calculator.py").write_text(CONTENT, encoding="utf-8")
    rr.git("add", "calculator.py", cwd=source)
    rr.git("-c", "user.name=Fixture", "-c", "user.email=demo@example.invalid",
           "commit", "--quiet", "-m", "Fixture", cwd=source)
    sha = rr.git("rev-parse", "HEAD", cwd=source)
    original = subprocess.check_output

    def offline_git(command, **kwargs):
        assert kwargs["env"]["GIT_ALLOW_PROTOCOL"] == "https"
        assert "GEMINI_API_KEY" not in kwargs["env"]
        kwargs["env"]["GIT_ALLOW_PROTOCOL"] = "file"
        return original(command, **kwargs)

    monkeypatch.setattr(subprocess, "check_output", offline_git)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    dest = tmp_path / "staged"
    rr.fetch_clean(source.as_uri(), "main", sha, dest)
    assert (dest / "calculator.py").read_text() == CONTENT
    with pytest.raises(rr.Refused, match="revision"):
        rr.fetch_clean(source.as_uri(), "main", "0" * 40, tmp_path / "reject")


def test_restore_after_rollback(case):
    case.sql("INSERT INTO code_modifications VALUES(2,'rolled_back')")
    assert "Restored repository 2" in case.run()


@pytest.fixture
def history(case, monkeypatch):
    monkeypatch.setenv("ENGINEOS_VERCEL_WORKSPACE_ID", WID)
    for col in ("id", "file_path", "original_content", "proposed_content",
                "applied_content", "is_new_file", "approved_at", "applied_at", "rolled_back_at"):
        case.sql("ALTER TABLE code_modifications ADD COLUMN " + col)
    case.sql("INSERT INTO code_modifications (repository_id,status) VALUES "
             "(2,'prepared'),(2,'rolled_back')")
    case.sql("INSERT INTO code_modifications VALUES "
             "(2,'validated',1,'calculator.py',:original,'first','first',0,1,2,NULL),"
             "(2,'applied',2,'calculator.py','first','second','second',0,3,4,NULL)",
             original=CONTENT)
    case.sql("UPDATE code_chunks SET content='second'")
    return case


def test_reconstructs_approved_chain_only(history):
    assert "Restored repository" in history.run()
    assert (history.target / "calculator.py").read_text() == "second"


@pytest.mark.parametrize("change", [
    "status='unknown'", "file_path='../outside.py'", "original_content='edited'",
    "proposed_content='different'", "applied_content=NULL", "is_new_file=1",
    "approved_at=NULL", "applied_at=NULL", "rolled_back_at=5", "status='prepared'",
])
def test_incomplete_history_never_installed(history, change):
    history.sql("UPDATE code_modifications SET " + change + " WHERE id=2")
    with pytest.raises(rr.Refused):
        history.run()
    assert not list(history.target.parent.iterdir())
