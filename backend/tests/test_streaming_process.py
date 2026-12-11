
import sys

import pytest

from app.services.sandbox.streaming_process import (
    StreamingProcessService,
)


def test_streaming_process_success():

    service = StreamingProcessService()

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            "print('hello')",
        ],
        timeout_seconds=10,
    )

    assert result.exit_code == 0
    assert result.stdout.strip() == "hello"
    assert result.stderr == ""
    assert result.timed_out is False


def test_streaming_process_failure():

    service = StreamingProcessService()

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            "import sys; sys.exit(2)",
        ],
        timeout_seconds=10,
    )

    assert result.exit_code == 2
    assert result.timed_out is False


def test_streaming_process_captures_stderr():

    service = StreamingProcessService()

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            "import sys; print('error', file=sys.stderr)",
        ],
        timeout_seconds=10,
    )

    assert result.stderr.strip() == "error"


def test_streaming_process_bounds_stdout():

    service = StreamingProcessService(
        max_output_bytes=1000
    )

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            "print('x' * 1000000)",
        ],
        timeout_seconds=10,
    )

    assert result.exit_code == 0

    assert result.stdout.endswith(
        "[Output truncated]"
    )

    assert len(result.stdout) < 1100


def test_streaming_process_bounds_stderr():

    service = StreamingProcessService(
        max_output_bytes=1000
    )

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            "import sys; sys.stderr.write('x' * 1000000)",
        ],
        timeout_seconds=10,
    )

    assert result.stderr.endswith(
        "[Output truncated]"
    )

    assert len(result.stderr) < 1100


def test_streaming_process_bounds_both_streams():

    service = StreamingProcessService(
        max_output_bytes=1000
    )

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            (
                "import sys; "
                "sys.stdout.write('x' * 1000000); "
                "sys.stderr.write('y' * 1000000)"
            ),
        ],
        timeout_seconds=10,
    )

    assert result.exit_code == 0

    assert len(result.stdout) < 1100
    assert len(result.stderr) < 1100

    assert "[Output truncated]" in result.stdout
    assert "[Output truncated]" in result.stderr


def test_streaming_process_timeout():

    service = StreamingProcessService()

    result = service.execute(
        command=[
            sys.executable,
            "-u",
            "-c",
            (
                "import time; "
                "print('started'); "
                "time.sleep(30)"
            ),
        ],
        timeout_seconds=2,
    )

    assert result.exit_code == 124
    assert result.timed_out is True
    assert "started" in result.stdout


def test_streaming_process_rejects_empty_command():

    service = StreamingProcessService()

    with pytest.raises(ValueError):

        service.execute(
            command=[],
            timeout_seconds=10,
        )


def test_streaming_process_rejects_invalid_timeout():

    service = StreamingProcessService()

    with pytest.raises(ValueError):

        service.execute(
            command=[sys.executable],
            timeout_seconds=0,
        )


def test_streaming_process_rejects_invalid_limit():

    with pytest.raises(ValueError):

        StreamingProcessService(
            max_output_bytes=0
        )


def test_streaming_process_handles_invalid_utf8():

    service = StreamingProcessService()

    result = service.execute(
        command=[
            sys.executable,
            "-c",
            "import sys; sys.stdout.buffer.write(bytes([255]))",
        ],
        timeout_seconds=10,
    )

    assert result.exit_code == 0
    assert result.stdout == "\ufffd"
