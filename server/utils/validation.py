"""Rules for values that come from the browser (URL, query string, form)."""

import re

# Subject codes and group names: letters, digits, "_" and "-" only.
# This blocks "../" (path traversal) and other characters with special meaning.
SAFE_NAME_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
_SAFE_NAME = re.compile(SAFE_NAME_PATTERN)

# Camera ids are device indexes 0-9 (list_camera scans the first 10).
_CAMERA_ID = re.compile(r"^[0-9]$")


def is_safe_name(value: str | None) -> bool:
    return value is not None and bool(_SAFE_NAME.fullmatch(value))


def is_valid_camera_id(value: str | None) -> bool:
    return value is not None and bool(_CAMERA_ID.fullmatch(value))
