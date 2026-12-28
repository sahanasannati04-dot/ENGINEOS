"""Isolated API regression. Only --live uses Vercel, Gemini and Redis run counters.

Never points at the deployment database or any existing workspace. The plan,
initial defect, embeddings and local retrieval are controlled inputs. The live
correction is restricted to a pre-approved synthetic arithmetic expression.
"""
import ast
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import traceback
from unittest.mock import Mock
from uuid import uuid4

ORIGINAL = "def power(a, b):\n    raise NotImplementedError\n"
DEFECT = 'def power(a, b):\n    """Return a raised to exponent b."""\n    return a * b\n'
FIXED = "def power(a, b):\n    return a ** b\n"
TESTS = ("from arithmetic import power\n\n"
         "def test_exponent():\n    assert power(2, 3) == 8\n\n"
         "def test_zero_exponent():\n    assert power(7, 0) == 1\n")


def check(ok, stage):
    if not ok:
        raise RuntimeError(stage)


def reviewed(source):
    tree = ast.parse(source)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        return False
    function = tree.body[0]
    if ast.get_docstring(function) is not None:
        function.body.pop(0)
    return ast.dump(tree) == ast.dump(ast.parse(FIXED))


def log(*values):
    print("ENGINEOS release", *values, flush=True)


def run(live):
    # Set these before importing the app, including its cached settings.
    os.environ.update(ENVIRONMENT="testing", JWT_SECRET_KEY=secrets.token_hex(32),
                      ENGINEOS_PYTHON_CLOUD="1", POSTGRES_PASSWORD="unused",
                      DATABASE_URL="postgresql+psycopg://test:unused@127.0.0.1:1/unused")
    from sqlalchemy import create_engine, select
    from fastapi.testclient import TestClient
    from app.db import session
    from app.db.base import Base
    from app.models import User, Project, Repository, CodeChunk, CodeModification
    from app.api.v1 import agent_questions as agent, engineering_workflows as workflows
    from app.services import workflow_executor_service as executor
    from app.services.sandbox import cloud_python, cloud_bridge
    from app.services.sandbox.sandbox_service import SandboxResult
    from app.services.repository_intelligence import file_reindex
    from app.services.tools import bug_analysis_tool
    from app.services.tools.code_modification_tool import prepare_code_modification
    from app.core.security import create_access_token
    from app.main import app

    engine = create_engine("sqlite:///release.db")
    session.SessionLocal.configure(bind=engine)
    Base.metadata.create_all(engine)
    wid = uuid4().hex
    root = Path("workspace") / wid
    (root / "tests").mkdir(parents=True)
    src = root / "arithmetic.py"
    src.write_text(ORIGINAL, encoding="utf-8")
    (root / "tests/test_arithmetic.py").write_text(TESTS, encoding="utf-8")
    (root / ".env").write_text("DUMMY=excluded", encoding="utf-8")
    file_reindex.GeminiEmbeddingProvider = Mock()
    file_reindex.GeminiEmbeddingProvider.return_value.embed_texts.side_effect = (
        lambda texts: [[0.1] * 128 for _ in texts])
    with session.SessionLocal() as db:
        db.add(User(id=1, email="fixture@example.org", full_name="Test", hashed_password="unused"))
        db.add(Project(id=1, name="Demo", owner_id=1))
        db.add(Repository(id=1, name="Powers", url="https://github.com/example/powers.git",
                          language="Python", status="ready", workspace_id=wid, project_id=1))
        db.commit()
        for name in ["arithmetic.py", "tests/test_arithmetic.py"]:
            file_reindex.refresh_file_index(db, 1, str(root), name)
        db.commit()

    def matches(db, repository_id, **kwargs):
        return [dict(path=c.path, start_line=c.start_line, end_line=c.end_line,
                     symbol_name=c.symbol_name, relevance_score=1.0, content=c.content)
                for c in db.scalars(select(CodeChunk).filter_by(repository_id=repository_id))]

    bug_analysis_tool.search_code = matches
    stages = ("repository_analysis", "implementation", "testing", "security", "documentation")
    plan = dict(objective="Implement exponentiation", summary="Exercise recovery",
                functional_requirements=["Compute integer powers"], constraints=[],
                non_functional_requirements=[], risks=[], assumptions=[],
                acceptance_criteria=["Both arithmetic tests pass"],
                tasks=[dict(task_id=i, title=stage, description=stage, stage=stage,
                            dependencies=[i-1] if i > 1 else [], acceptance_criteria=[stage])
                       for i, stage in enumerate(stages, 1)])
    workflows.workflow_service.planning_service.provider = Mock()
    workflows.workflow_service.planning_service.provider.generate.return_value = json.dumps(plan)

    def propose(db, repository_id, user_request):
        result = prepare_code_modification(db, repository_id, user_request,
                                           file_path="arithmetic.py",
                                           proposed_content=DEFECT, operation="prepare")
        return {"steps": [{"tool_name": "prepare_code_modification", "result": result}]}

    executor.run_agent_tool = propose
    if not live:
        cloud_python.reserve_run = lambda _: None

        def offline(files, *args, **kwargs):
            check(set(files) == {"arithmetic.py", "tests/test_arithmetic.py"}, "snapshot")
            check(files["tests/test_arithmetic.py"].decode().splitlines() == TESTS.splitlines(), "tests")
            source = files["arithmetic.py"].decode()
            if reviewed(source):
                return SandboxResult(exit_code=0, stdout="2 passed", stderr="", timed_out=False)
            check(source.splitlines() == DEFECT.splitlines(), "unexpected source")
            return SandboxResult(exit_code=1, stdout="2 failed: 6 != 8", stderr="", timed_out=False)

        cloud_bridge.execute = offline
        agent.corrective_proposal_service.provider = Mock()
        agent.corrective_proposal_service.provider.generate.return_value = json.dumps(
            dict(action="prepare_fix", proposed_content=FIXED, reason="Replace multiplication."))

    with TestClient(app) as api:
        base = "/api/v1/engineering-workflows"
        mods = "/api/v1/agent-questions/1/1/modifications"
        check(api.post(mods + "/1/approve").status_code == 401, "unauthenticated access")
        api.headers["Authorization"] = "Bearer " + create_access_token(subject="1")

        def post(path, expected, **kw):
            response = api.post(path, **kw)
            if not response.is_success:
                log("HTTP", response.status_code, path)
                if not live:
                    print(response.text[:360])
                raise RuntimeError("route")
            data = response.json()
            if data.get("status") != expected:
                log("unexpected status", data.get("status"), "expected", expected)
                if not live:
                    print(str(data)[-1400:])
                raise RuntimeError("state")
            return data

        wf = post(base + "/repository/1", "planned", json={"requirement": "Implement powers."})
        url = base + "/" + str(wf["workflow_id"])
        check(api.post(url + "/execute").status_code == 409, "plan gate")
        post(url + "/approve", "approved")
        waiting = post(url + "/execute", "awaiting_approval")
        check(src.read_text() == ORIGINAL, "unapproved write")
        mid, = waiting["tasks"][1]["result"]["modification_ids"]
        log("auth, planning, inspection and approval gates passed")
        parent = f"{mods}/{mid}"
        failed = post(parent + "/approve", "validation_failed")
        check(src.read_text() == DEFECT, "unapproved correction")
        detail = failed["validation"]
        check(detail["validation"]["exit_code"] == 1, "failure control")
        correction = detail.get("corrective_proposal", {})
        check(correction.get("status") == "prepared", "automatic recovery")
        child_id = correction["modification_id"]
        with session.SessionLocal() as db:
            child = db.get(CodeModification, child_id)
            check(child.parent_modification_id == mid and child.status == "prepared"
                  and reviewed(child.proposed_content), "correction review")
        log("intentional failure caught, correction reviewed", "Gemini" if live else "stub")
        child_url = f"{mods}/{child_id}"
        result = post(child_url + "/approve", "validated")
        check("2 passed" in result["validation"]["validation"]["stdout"], "positive control")
        check(api.post(child_url + "/approve").status_code == 409, "duplicate approval")
        log("correction validated, two tests passed, duplicate approval blocked")
        post(url + "/reconcile", "running")
        done = post(url + "/execute", "completed")
        check(done["completed_tasks"] == 5 and done["final_report"], "final report")
        log("five workflow stages completed, report generated")
        post(child_url + "/rollback", "rolled_back")
        post(parent + "/rollback", "rolled_back")
        check(src.read_text() == ORIGINAL, "rollback")
        with session.SessionLocal() as db:
            indexed = db.scalar(select(CodeChunk.content).filter_by(path="arithmetic.py"))
            check(indexed.strip() == ORIGINAL.strip(), "rollback index")
        log("rollback and index verified, PASS", "cloud" if live else "offline")
    engine.dispose()


if __name__ == "__main__":
    live = sys.argv[1:] == ["--live"]
    if sys.argv[1:] not in (["--live"], ["--offline"]):
        raise SystemExit(2)
    try:
        if live:
            from app.services.sandbox.validation_probe import claim
            label = os.environ["ENGINEOS_RELEASE_PROBE"]
            if not label.startswith("release-") or not claim(label):
                raise SystemExit(0)
            from app.core.config import get_settings
            get_settings.cache_clear()
        with TemporaryDirectory(prefix="engineos-check-") as folder:
            previous = os.getcwd()
            try:
                os.chdir(folder)
                run(live)
            finally:
                os.chdir(previous)
    except Exception as exc:
        if not live:
            raise
        log("failed", type(exc).__name__, [(Path(t.filename).name, t.lineno)
                                          for t in traceback.extract_tb(exc.__traceback__)[-5:]])
        raise SystemExit(1)
