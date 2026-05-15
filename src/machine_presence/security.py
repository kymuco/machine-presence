from __future__ import annotations

import re

REDACTION_TEXT = "<redacted>"

_BEARER_PATTERN = re.compile(
    r"\b(Bearer\s+)([A-Za-z0-9._~+/=-]+)",
    flags=re.IGNORECASE,
)
_KEY_VALUE_PATTERN = re.compile(
    r"\b("
    r"token|access_token|refresh_token|api_key|apikey|secret|password|authorization"
    r")(\s*[:=]\s*)([^&\s,;]+)",
    flags=re.IGNORECASE,
)


def redact_secrets(value: str | None) -> str | None:
    if value is None:
        return None

    redacted = _BEARER_PATTERN.sub(rf"\1{REDACTION_TEXT}", value)
    return _KEY_VALUE_PATTERN.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{REDACTION_TEXT}",
        redacted,
    )
