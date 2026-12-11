
import subprocess
from dataclasses import dataclass
from threading import Thread

from app.services.sandbox.bounded_output import (
    BoundedOutput,
)
from app.services.sandbox.sandbox_service import (
    SandboxExecutionError,
)


@dataclass
class StreamingProcessResult:

    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool


class StreamingProcessService:

    def __init__(
        self,
        max_output_bytes: int = 100000,
    ):

        if max_output_bytes <= 0:
            raise ValueError(
                "max_output_bytes must be greater than zero."
            )

        self.max_output_bytes = max_output_bytes

    @staticmethod
    def _read_stream(
        stream,
        output: BoundedOutput,
        errors: list,
    ) -> None:

        try:

            while True:

                chunk = stream.read(8192)

                if not chunk:
                    break

                output.append(chunk)

        except (OSError, ValueError) as exc:
            errors.append(exc)

        finally:
            stream.close()

    def execute(
        self,
        command: list[str],
        timeout_seconds: int,
    ) -> StreamingProcessResult:

        if not command:
            raise ValueError(
                "Command cannot be empty."
            )

        if timeout_seconds <= 0:
            raise ValueError(
                "Timeout must be greater than zero."
            )

        stdout_buffer = BoundedOutput(
            self.max_output_bytes
        )

        stderr_buffer = BoundedOutput(
            self.max_output_bytes
        )

        reader_errors = []

        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            shell=False,
            bufsize=0,
        )

        stdout_thread = Thread(
            target=self._read_stream,
            args=(
                process.stdout,
                stdout_buffer,
                reader_errors,
            ),
            daemon=True,
        )

        stderr_thread = Thread(
            target=self._read_stream,
            args=(
                process.stderr,
                stderr_buffer,
                reader_errors,
            ),
            daemon=True,
        )

        timed_out = False

        try:

            stdout_thread.start()
            stderr_thread.start()

            try:

                process.wait(
                    timeout=timeout_seconds
                )

            except subprocess.TimeoutExpired:

                timed_out = True

                process.kill()

                process.wait(timeout=10)

        finally:

            if process.poll() is None:

                process.kill()
                process.wait(timeout=10)

            for thread in (
                stdout_thread,
                stderr_thread,
            ):

                if thread.ident is not None:
                    thread.join(timeout=5)

        if (
            stdout_thread.is_alive()
            or stderr_thread.is_alive()
        ):
            raise SandboxExecutionError(
                "Process output readers did not terminate."
            )

        if reader_errors:
            raise SandboxExecutionError(
                "Unable to capture process output."
            )

        return StreamingProcessResult(
            exit_code=(
                124
                if timed_out
                else process.returncode
            ),
            stdout=stdout_buffer.get_text(),
            stderr=stderr_buffer.get_text(),
            timed_out=timed_out,
        )
