import json
import math

MAX_METADATA_BYTES = 256000
MAX_TOOL_STEPS = 5
MAX_STEP_BYTES = 48000
MAX_SOURCES = 50

def _json_safe(value):
    return json.loads(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
        )
    )

def _size(value):
    return len(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    )

SENSITIVE_KEYS = {
    "db",
    "repository_path",
    "workspace_path",
    "absolute_path",
    "password",
    "hashed_password",
    "api_key",
    "gemini_api_key",
    "jwt_secret_key",
    "access_token",
    "refresh_token",
    "authorization",
    "credentials",
    "secret",
    "environment",
    "env",
}

def filter_sensitive_metadata(value, depth=0):
    if depth > 30:
        return "[Nested metadata omitted]"

    if isinstance(value, dict):
        return {
            key: filter_sensitive_metadata(
                item,
                depth + 1,
            )
            for key, item in value.items()
            if str(key).lower() not in SENSITIVE_KEYS
        }

    if isinstance(value, list):
        return [
            filter_sensitive_metadata(item, depth + 1)
            for item in value
        ]

    return value

def normalize_tool_steps(steps):
    if steps is None:
        return None

    if not isinstance(steps, list):
        return []

    normalized = []

    for step in steps[:MAX_TOOL_STEPS]:
        if not isinstance(step, dict):
            continue

        arguments = step.get("arguments", {})

        if not isinstance(arguments, dict):
            arguments = {}

        item = {
            "step": len(normalized) + 1,
            "tool_name": str(
                step.get("tool_name", "unknown")
            )[:100],
            "arguments": {
                key: value
                for key, value in arguments.items()
                if key in {
                    "repository_id",
                    "query",
                    "path",
                    "file_path",
                    "symbol_name",
                    "target",
                    "operation",
                    "test_target",
                    "limit",
                }
            },
            "result": filter_sensitive_metadata(
                step.get("result")
            ),
        }

        try:
            item = _json_safe(item)

            if _size(item) > MAX_STEP_BYTES:
                item["result"] = {
                    "truncated": True,
                    "message": (
                        "Tool result exceeded the "
                        "conversation storage limit."
                    ),
                }

            if _size(item) > MAX_STEP_BYTES:
                item["arguments"] = {}

        except (TypeError, ValueError, OverflowError):
            item["arguments"] = {}
            item["result"] = {
                "omitted": True,
                "message": (
                    "Tool result could not be stored "
                    "as valid JSON."
                ),
            }

        if _size(normalized + [item]) > MAX_METADATA_BYTES:
            break

        normalized.append(item)

    return normalized

def normalize_sources(sources):
    if sources is None:
        return None

    if not isinstance(sources, list):
        return []

    normalized = []

    for source in sources[:MAX_SOURCES]:
        if not isinstance(source, dict):
            continue

        path = source.get("path")

        if not isinstance(path, str) or not path:
            continue

        symbol = source.get("symbol_name")
        score = source.get("relevance_score", 0.0)

        if (
            not isinstance(score, (int, float))
            or not math.isfinite(score)
        ):
            score = 0.0

        item = {
            "path": path[:1000],
            "symbol_name": (
                symbol[:500]
                if isinstance(symbol, str)
                else None
            ),
            "start_line": (
                source.get("start_line")
                if type(source.get("start_line")) is int
                else None
            ),
            "end_line": (
                source.get("end_line")
                if type(source.get("end_line")) is int
                else None
            ),
            "chunk_type": str(
                source.get("chunk_type", "unknown")
            )[:100],
            "relevance_score": float(score),
        }

        if _size(normalized + [item]) > MAX_METADATA_BYTES:
            break

        normalized.append(item)

    return normalized
