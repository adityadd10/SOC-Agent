"""Shared helpers used by more than one per-source mapper. Not domain logic —
just string/parsing utilities specific to how these particular raw formats
are written, which is exactly what infrastructure/ is for.
"""

from __future__ import annotations

import re
from datetime import datetime

_CAMEL_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")


def camel_to_snake(name: str) -> str:
    """ "ConsoleLogin" -> "console_login", "GetObject" -> "get_object". Used
    for AWS/Azure/GCP API method names, which arrive PascalCase/camelCase.
    """
    return _CAMEL_BOUNDARY.sub("_", name).lower()


def parse_iso(value: str) -> datetime:
    """All 8 generators emit `datetime.isoformat()` (Module M13/M14) — this
    is the inverse. A real collector's timestamp format would need its own
    parsing here; that's a per-mapper concern when a real source is added.
    """
    return datetime.fromisoformat(value)
