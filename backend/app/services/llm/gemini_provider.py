import logging
import time

import httpx
from google import genai
from google.genai import types
from app.core.config import get_settings
from app.services.llm.provider import LLMProvider

logger = logging.getLogger("engineos.performance")


class GeminiProvider(LLMProvider):
    def __init__(self, model=None, max_retries=None):
        settings = get_settings()

        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is not configured.")

        self.model = model or settings.gemini_model
        self.max_retries = (
            settings.gemini_max_retries
            if max_retries is None
            else max_retries
        )

        if type(self.max_retries) is not int or not 0 <= self.max_retries <= 3:
            raise ValueError("Invalid Gemini retry limit.")

        self.models = list(dict.fromkeys([
            self.model,
            *(
                name.strip()
                for name in settings.gemini_fallback_models.split(",")
                if name.strip()
            ),
        ]))

        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=settings.gemini_timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    def _is_quota_exhausted_error(self, error):
        message = str(error).lower()
        return any(marker in message for marker in (
            "daily quota",
            "per day",
            "perday",
            "requests_per_day",
            "billing quota",
        ))

    def _is_retryable_error(self, error):
        if type(error).__name__ in {
            "APITimeoutError",
            "APIConnectionError",
        }:
            return True

        code = getattr(error, "code", None)

        if code is not None:
            return str(code) in {
                "408", "429", "500", "502", "503", "504"
            }

        return isinstance(
            error,
            (httpx.TransportError, TimeoutError, ConnectionError)
        ) or any(
            marker in str(error).lower()
            for marker in (
                "503",
                "429",
                "service unavailable",
                "rate limit",
                "resource_exhausted",
                "temporarily unavailable",
                "unexpected_eof_while_reading",
                "connection reset",
                "connection aborted",
                "connection refused",
                "timed out",
                "read timeout",
                "high demand",
            )
        )

    def generate(self, prompt, system_prompt=None):
        if not prompt.strip():
            return ""

        inputs = prompt

        if system_prompt:
            inputs = (
                f"System instructions:\n{system_prompt}\n\n"
                f"User request:\n{prompt}"
            )

        for attempt in range(self.max_retries + 1):
            model = self.models[attempt % len(self.models)]
            started = time.perf_counter()

            try:
                response = self.client.interactions.create(
                    model=model,
                    input=inputs,
                )

                output = response.output_text

                if not isinstance(output, str) or not output.strip():
                    raise RuntimeError(
                        "Gemini returned an empty response."
                    )

                logger.info(
                    "Gemini model=%s attempt=%d duration=%.3fs",
                    model,
                    attempt + 1,
                    time.perf_counter() - started,
                )

                return output

            except Exception as error:
                logger.warning(
                    "Gemini model=%s attempt=%d failed; type=%s",
                    model,
                    attempt + 1,
                    type(error).__name__,
                )

                if self._is_quota_exhausted_error(error):
                    raise RuntimeError(
                        "Gemini API daily quota exhausted."
                    ) from error

                if not self._is_retryable_error(error):
                    raise RuntimeError(
                        "Gemini could not complete the AI request."
                    ) from error

                if attempt == self.max_retries:
                    raise RuntimeError(
                        "Gemini service temporarily unavailable "
                        "after bounded retries."
                    ) from error

                time.sleep(min(2 ** attempt, 4))

        raise RuntimeError("Gemini generation failed unexpectedly.")
