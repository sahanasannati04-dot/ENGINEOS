from abc import ABC, abstractmethod
import hashlib
import math
import logging
import random
import re
import time
import threading

import httpx
from google.genai import errors

logger = logging.getLogger(__name__)

from google import genai
from google.genai import types

from app.core.config import get_settings



def _is_daily_quota_exhausted(exc):
    message = str(exc).lower()

    markers = (
        "requests per day",
        "tokens per day",
        "perday",
        "per_day",
        "daily quota",
        "daily limit",
    )

    return any(marker in message for marker in markers)

def _get_retry_delay(exc):
    message = str(exc)

    structured = re.search(
        r"""['"]retryDelay['"]\s*:\s*['"]([0-9.]+)s['"]""",
        message,
        re.IGNORECASE,
    )

    if structured:
        return float(structured.group(1))

    match = re.search(
        r"retry in\s+((?:\d+(?:\.\d+)?[hms]\s*)+)",
        message,
        re.IGNORECASE,
    )

    if not match:
        return None

    units = {
        "h": 3600,
        "m": 60,
        "s": 1,
    }

    return sum(
        float(value) * units[unit.lower()]
        for value, unit in re.findall(
            r"(\d+(?:\.\d+)?)([hms])",
            match.group(1),
            re.IGNORECASE,
        )
    )

class EmbeddingRateLimiter:
    def __init__(
        self,
        units_per_minute=24000,
        requests_per_minute=90,
    ):
        self.units_per_minute = units_per_minute
        self.requests_per_minute = requests_per_minute
        self.lock = threading.Lock()
        self.next_request = 0.0

    def acquire(self, text):
        # UTF-8 byte count is a conservative heuristic,
        # not an exact Gemini tokenizer measurement.
        units = max(
            1,
            len(text.encode("utf-8")),
        )

        interval = max(
            60.0 * units / self.units_per_minute,
            60.0 / self.requests_per_minute,
        )

        with self.lock:
            now = time.monotonic()
            delay = max(
                0.0,
                self.next_request - now,
            )

            if delay:
                time.sleep(delay)

            self.next_request = (
                time.monotonic() + interval
            )

_EMBEDDING_LIMITER = EmbeddingRateLimiter()

class EmbeddingProvider(ABC):

    @abstractmethod
    def embed_text(
        self,
        text: str,
    ) -> list[float]:
        raise NotImplementedError

    def embed_texts(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        return [
            self.embed_text(text)
            for text in texts
        ]


class LocalEmbeddingProvider(EmbeddingProvider):

    def __init__(
        self,
        dimensions: int = 128,
    ):
        self.dimensions = dimensions

    def embed_text(
        self,
        text: str,
    ) -> list[float]:
        vector = []

        for index in range(self.dimensions):
            digest = hashlib.sha256(
                f"{index}:{text}".encode("utf-8")
            ).digest()

            value = int.from_bytes(
                digest[:4],
                byteorder="big",
            )

            normalized = (
                (value / 2**32) * 2
            ) - 1

            vector.append(normalized)

        magnitude = math.sqrt(
            sum(value * value for value in vector)
        )

        if magnitude == 0:
            return vector

        return [
            value / magnitude
            for value in vector
        ]


class GeminiEmbeddingProvider(EmbeddingProvider):
    """
    Semantic embedding provider using Google's Gemini Embedding API.
    """

    def __init__(
        self,
        model: str = "gemini-embedding-2",
        dimensions: int = 128,
    ):
        settings = get_settings()

        if not settings.gemini_api_key:
            raise ValueError(
                "GEMINI_API_KEY is not configured."
            )

        self.model = model
        self.dimensions = dimensions

        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=getattr(
                    settings, "gemini_timeout_ms", 20000
                ),
                retry_options=types.HttpRetryOptions(
                    attempts=1
                ),
            ),
        )
        self.rate_limiter = _EMBEDDING_LIMITER

    def embed_text(
        self,
        text: str,
    ) -> list[float]:
        if not text.strip():
            return [0.0] * self.dimensions

        result = self._embed_with_retry(text)

        if not result.embeddings:
            raise RuntimeError(
                "Gemini returned no embedding."
            )

        values = result.embeddings[0].values

        if values is None:
            raise RuntimeError(
                "Gemini returned an empty embedding."
            )

        if len(values) != self.dimensions:
            raise RuntimeError(
                "Gemini returned an unexpected "
                f"embedding dimension: {len(values)}"
            )

        if not all(
            type(value) in (int, float)
            and math.isfinite(value)
            for value in values
        ):
            raise RuntimeError(
                "Gemini returned invalid embedding values."
            )

        return list(values)

    def _embed_with_retry(self, text):
        max_attempts = 6

        for attempt in range(max_attempts):
            try:
                limiter = getattr(
                    self, "rate_limiter", None
                )

                if limiter is not None:
                    limiter.acquire(text)

                return self.client.models.embed_content(
                    model=self.model,
                    contents=text,
                    config=types.EmbedContentConfig(
                        output_dimensionality=self.dimensions,
                    ),
                )

            except errors.APIError as exc:
                code = getattr(exc, "code", None)

                if code not in (408, 429, 500, 502, 503, 504):
                    raise

                if attempt == max_attempts - 1:
                    raise

                if code == 429:
                    retry_delay = _get_retry_delay(exc)

                    if _is_daily_quota_exhausted(exc):
                        logger.error(
                            "Gemini daily embedding quota exhausted. "
                            "Provider retry delay: %s seconds. "
                            "Stopping automatic retries.",
                            retry_delay,
                        )
                        raise

                    delay = (
                        retry_delay + 2
                        if retry_delay is not None
                        else 65
                    )

                    delay = max(5, delay)

                    if delay > 120:
                        logger.warning(
                            "Gemini retry delay exceeds the "
                            "automatic retry budget: %.1f seconds.",
                            delay,
                        )
                        raise

                else:
                    delay = min(60, 2 ** (attempt + 1))

                delay += random.uniform(0, 1)

                logger.warning(
                    "Gemini API status %s. "
                    "Retry %s/%s in %.1f seconds.",
                    code,
                    attempt + 1,
                    max_attempts - 1,
                    delay,
                )

                time.sleep(delay)

            except Exception as exc:
                retryable = (
                    isinstance(
                        exc,
                        (
                            httpx.TransportError,
                            TimeoutError,
                            ConnectionError,
                        ),
                    )
                    or type(exc).__name__ in {
                        "APITimeoutError",
                        "APIConnectionError",
                    }
                )

                if not retryable:
                    raise

                if attempt == max_attempts - 1:
                    raise

                delay = min(
                    60,
                    2 ** (attempt + 1),
                ) + random.uniform(0, 1)

                logger.warning(
                    "Temporary Gemini connection failure. "
                    "Retry %s/%s in %.1f seconds.",
                    attempt + 1,
                    max_attempts - 1,
                    delay,
                )

                time.sleep(delay)

    def embed_texts(self, texts):
        total = len(texts)
        vectors = []
        cache = {}

        logger.info(
            "Starting embedding generation for %s chunks.",
            total,
        )

        for index, text in enumerate(texts, start=1):
            if text not in cache:
                cache[text] = self.embed_text(text)

            vectors.append(list(cache[text]))

            if index % 10 == 0 or index == total:
                logger.info(
                    "Embedding progress: %s/%s (%.1f%%)",
                    index,
                    total,
                    index * 100 / total,
                )

        return vectors
