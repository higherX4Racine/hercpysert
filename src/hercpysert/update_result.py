## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Capture results of trying to modify the database."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .typedefs import Conflict, Key, Record


@dataclass
class UpdateResult:
    r"""What an update did.

    Attributes
    ----------
    added: list[Key]
        The keys of the rows inserted.
    changes: list[tuple[Key, str, Any, Any]]
        Each field updated, as ``(key, field, old, new)``.
    rejected: list[tuple[Key | Record, str]]
        Each record or key that wasn't written, with the reason.
    conflicts: list[Conflict]
        Each disagreement in a :class:`~hercpysert.Review` field, as
        ``(key, field, kept, reported)``: first those within the batch, then
        those with stored rows.
    """

    added: list[Key] = field(default_factory=list)
    changes: list[tuple[Key, str, Any, Any]] = field(default_factory=list)
    rejected: list[tuple[Key | Record, str]] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
