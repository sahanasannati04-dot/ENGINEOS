
from threading import Lock


class BoundedOutput:

    TRUNCATION_MESSAGE = "\n[Output truncated]"

    def __init__(
        self,
        max_bytes: int = 100000,
    ):

        if max_bytes <= 0:
            raise ValueError(
                "max_bytes must be greater than zero."
            )

        self.max_bytes = max_bytes
        self._buffer = bytearray()
        self._truncated = False
        self._lock = Lock()

    def append(self, data: bytes) -> None:

        if not isinstance(data, bytes):
            raise TypeError(
                "Output data must be bytes."
            )

        if not data:
            return

        with self._lock:

            remaining = (
                self.max_bytes - len(self._buffer)
            )

            if remaining > 0:
                self._buffer.extend(
                    data[:remaining]
                )

            if len(data) > remaining:
                self._truncated = True

    @property
    def truncated(self) -> bool:

        with self._lock:
            return self._truncated

    @property
    def size(self) -> int:

        with self._lock:
            return len(self._buffer)

    def get_text(self) -> str:

        with self._lock:

            output = self._buffer.decode(
                "utf-8",
                errors="replace",
            )

            if self._truncated:
                output += self.TRUNCATION_MESSAGE

            return output
