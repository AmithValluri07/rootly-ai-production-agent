
import re
from typing import Any


SECRET_PATTERNS = [
    re.compile(
        r'(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|'
        r'client[_-]?secret|password|passwd|secret)'
        r'(\s*[=:]\s*)(["\']?)[^\s,;\'"&]+'
    ),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]


def redact_text(value: str) -> str:
    """Redact common credential patterns from text."""

    if not isinstance(value, str):
        raise TypeError("value must be a string")

    redacted = value

    for pattern in SECRET_PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(
                lambda match: (
                    match.group(1)
                    + match.group(2)
                    + "[REDACTED]"
                ),
                redacted,
            )
        else:
            redacted = pattern.sub("[REDACTED]", redacted)

    return redacted


def redact_secrets(value: Any) -> Any:
    """Recursively redact strings in dictionaries and lists."""

    if isinstance(value, str):
        return redact_text(value)

    if isinstance(value, dict):
        return {
            key: redact_secrets(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [
            redact_secrets(item)
            for item in value
        ]

    if isinstance(value, tuple):
        return tuple(
            redact_secrets(item)
            for item in value
        )

    return value
