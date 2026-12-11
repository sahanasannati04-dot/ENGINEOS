
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services.sandbox.bounded_output import (
    BoundedOutput,
)


def test_preserves_normal_output():

    output = BoundedOutput(max_bytes=100)

    output.append(b"Hello")
    output.append(b" World")

    assert output.get_text() == "Hello World"
    assert output.size == 11
    assert output.truncated is False


def test_truncates_large_output():

    output = BoundedOutput(max_bytes=10)

    output.append(b"x" * 1000000)

    assert output.size == 10
    assert output.truncated is True

    assert output.get_text() == (
        "xxxxxxxxxx\n[Output truncated]"
    )


def test_exact_limit_is_not_truncated():

    output = BoundedOutput(max_bytes=5)

    output.append(b"12345")

    assert output.size == 5
    assert output.truncated is False
    assert output.get_text() == "12345"


def test_additional_output_is_discarded():

    output = BoundedOutput(max_bytes=5)

    output.append(b"12345")
    output.append(b"67890")

    assert output.size == 5
    assert output.truncated is True


def test_empty_output():

    output = BoundedOutput()

    output.append(b"")

    assert output.get_text() == ""
    assert output.size == 0
    assert output.truncated is False


def test_invalid_utf8_is_handled():

    output = BoundedOutput()

    output.append(b"\xff\xfe")

    assert output.get_text() == "\ufffd\ufffd"


@pytest.mark.parametrize(
    "limit",
    [0, -1, -100],
)
def test_rejects_invalid_limits(limit):

    with pytest.raises(
        ValueError,
        match="max_bytes must be greater than zero",
    ):
        BoundedOutput(max_bytes=limit)


def test_rejects_non_bytes():

    output = BoundedOutput()

    with pytest.raises(TypeError):
        output.append("invalid")


def test_concurrent_output_remains_bounded():

    output = BoundedOutput(max_bytes=1000)

    with ThreadPoolExecutor(
        max_workers=8
    ) as executor:

        list(
            executor.map(
                output.append,
                [b"x" * 100] * 100,
            )
        )

    assert output.size == 1000
    assert output.truncated is True
