## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Capture results of trying to modify the database."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .typedefs import Key, Record


@dataclass
class UpdateResult:
    r"""What an update did: rows added, fields changed, records rejected."""

    added: list[Key] = field(default_factory=list)
    changes: list[tuple[Key, str, Any, Any]] = field(default_factory=list)
    rejected: list[tuple[Key | Record, str]] = field(default_factory=list)
