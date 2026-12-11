import json
import re

def parse_json_object(response: str) -> dict:
    """Parse a JSON object or a single Markdown JSON block."""

    if not isinstance(response, str):
        raise ValueError("AI response must be text.")

    text = response.strip().lstrip("\ufeff").strip()

    fenced = re.fullmatch(
        r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n?```",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if fenced:
        text = fenced.group(1).strip()

    result = json.loads(text)

    if not isinstance(result, dict):
        raise ValueError("AI response must be a JSON object.")

    return result
