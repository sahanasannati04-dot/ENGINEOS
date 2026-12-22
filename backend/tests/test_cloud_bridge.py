"""Exercise real request framing, authentication, routing and SDK boundaries offline."""
from http.server import ThreadingHTTPServer
import importlib.util
from pathlib import Path
import threading
from unittest.mock import MagicMock

import httpx
import pytest
from vercel.sandbox import sync as sdk

from app.services.sandbox import cloud_bridge as bridge
from app.services.sandbox import cloud_fixture as fixture

spec = importlib.util.spec_from_file_location(
    "validation_handler", Path(__file__).resolve().parents[2] / "frontend/api/validate.py"
)
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)
KEY = "ab" * 32
DATA = {"calculator.py": b"def add(a,b): return a+b",
        "test_calculator.py": b"from calculator import add\ndef test_add(): assert add(2,3)==5"}


@pytest.fixture
def endpoint(monkeypatch):
    monkeypatch.setenv("ENGINEOS_VALIDATION_KEY", KEY)
    with ThreadingHTTPServer(("127.0.0.1", 0), api.handler) as httpd:
        url = f"http://127.0.0.1:{httpd.server_port}/api/validate"
        monkeypatch.setattr(bridge, "ENDPOINT", url)
        thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield url
        finally:
            httpd.shutdown()
            thread.join()


def test_auth_scope_and_replay(endpoint, monkeypatch):
    mock = MagicMock(return_value={"exit_code": 0, "stdout": "ok", "stderr": ""})
    monkeypatch.setattr(api, "run", mock)
    body, headers = bridge.signed_request(DATA, KEY)
    with httpx.Client(trust_env=False) as client:
        assert client.get(endpoint).status_code == 405
        assert client.post(endpoint, content=body).status_code == 403
        assert client.post(endpoint, content=body+b" ", headers=headers).status_code == 403
        assert client.post(endpoint, content=body, headers=headers).status_code == 200
        assert client.post(endpoint, content=body, headers=headers).status_code == 403
    mock.assert_called_once_with(DATA)
    assert not api.authenticate({**headers, "X-Engineos-Time": "1000000000"}, body)


@pytest.mark.parametrize("content", [b"{}", b"null", b'{"../test.py":"YQ=="}',
                                    b'{"test_calculator.py":"YQ==","calculator.py":"!"}'])
def test_invalid_payload(content):
    with pytest.raises(ValueError):
        api.unpack(content)


@pytest.mark.parametrize("code", [0, 1, 124])
def test_end_to_end_with_mock_vm(endpoint, monkeypatch, tmp_path, code):
    box = MagicMock()
    box.__enter__.return_value = box
    create = MagicMock(return_value=box)
    monkeypatch.setattr(sdk, "create_sandbox", create)

    def run(command, args, **opts):
        if command == "timeout":
            opts["stdout"].write(b"X"*40000)
        return MagicMock(returncode=code)
    box.run_command.side_effect = run
    for name, data in DATA.items():
        (tmp_path/name).write_bytes(data)
    result = fixture.CloudFixture().execute(["python", "-m", "pytest"], str(tmp_path))
    assert result.exit_code == code and result.timed_out == (code == 124)
    assert len(result.stdout) == 32768
    assert not create.call_args.kwargs["persistent"] and create.call_args.kwargs["destroy"]
    calls = [x[0] for x in box.mock_calls]
    assert calls.index("update_network_policy") < calls.index("fs.write_bytes")
    assert box.fs.write_bytes.call_count == 2
    box.__exit__.assert_called_once()


def test_isolation_failure(endpoint, monkeypatch):
    vm = MagicMock()
    vm.__enter__.return_value = vm
    vm.update_network_policy.side_effect = RuntimeError("private")
    monkeypatch.setattr(sdk, "create_sandbox", lambda **kw: vm)
    with pytest.raises(bridge.SandboxExecutionError, match="HTTP 503"):
        bridge.execute(DATA, KEY)
    vm.fs.write_bytes.assert_not_called()
    vm.__exit__.assert_called_once()


@pytest.mark.parametrize("payload", [None, {}, {"exit_code": False, "stdout": "", "stderr": ""},
                                    {"exit_code": 0, "stdout": [], "stderr": ""}])
def test_bad_response_never_passes(endpoint, monkeypatch, payload):
    monkeypatch.setattr(api, "run", lambda _: payload)
    with pytest.raises(bridge.SandboxExecutionError):
        bridge.execute(DATA, KEY)


@pytest.mark.parametrize("negative,complete", [(1, True), (0, False), (124, False)])
def test_probe_pipeline(tmp_path, monkeypatch, capsys, negative, complete):
    from hashlib import sha256
    from app.services.sandbox import validation_probe as probe

    wid = "c"*32
    root = tmp_path / wid
    root.mkdir()
    for name, content in DATA.items():
        (root/name).write_bytes(content)
    monkeypatch.setattr(probe, "BASELINE", {n: sha256(x).hexdigest() for n, x in DATA.items()})
    monkeypatch.setenv("ENGINEOS_VALIDATION_PROBE", "test-1")
    monkeypatch.setenv("ENGINEOS_VERCEL_WORKSPACE_ID", wid)
    monkeypatch.setenv("ENGINEOS_VALIDATION_KEY", KEY)
    monkeypatch.setattr(fixture, "_expected_path", lambda _: root)
    monkeypatch.setattr(probe, "claim", lambda _: True)
    send = MagicMock(side_effect=[
        bridge.SandboxResult(exit_code=0, timed_out=False, stdout="5 passed", stderr=""),
        bridge.SandboxResult(exit_code=negative, timed_out=negative == 124, stdout="1 failed", stderr=""),
    ])
    monkeypatch.setattr(bridge, "execute", send)
    probe.run()
    logs = capsys.readouterr().out
    assert "passed all 5" in logs
    assert ("Probe complete" in logs) == complete
    assert KEY not in logs and send.call_count == 2
    assert send.call_args_list[0].args[0] == DATA
    assert (root/"calculator.py").read_bytes() == DATA["calculator.py"]
    (root/"calculator.py").write_bytes(b"changed")
    probe.run()
    assert send.call_count == 2
    assert "probe stopped" in capsys.readouterr().out
