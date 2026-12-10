## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Normalize raw field values before they are compared or stored."""

from typing import Any


def clean(value: Any) -> Any:
    r"""Strip surrounding whitespace from strings; leave other values alone."""
    return value.strip() if isinstance(value, str) else value


def is_blank(value: Any) -> bool:
    r"""True for ``None`` and the empty string."""
    return value is None or value == ""
