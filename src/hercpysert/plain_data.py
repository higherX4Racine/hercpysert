## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Checks shared by the readers of plain data, such as ``Updater.from_dict``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def check_entry(what: str, entry: object, *allowed: str) -> Mapping[str, Any]:
    r"""``entry`` itself, once it is known to be a mapping with only ``allowed`` keys.

    An entry may leave out any of the ``allowed`` keys.

    Parameters
    ----------
    what: str
        What ``entry`` describes, such as ``"field settings"``; error messages
        start with it.
    entry: object
        The plain data to check.
    allowed: str
        The keys ``entry`` may have.

    Raises
    ------
    TypeError
        If ``entry`` isn't a mapping.
    ValueError
        If ``entry`` has keys other than ``allowed``.
    """
    if not isinstance(entry, Mapping):
        raise TypeError(f"{what} must be a mapping, not {type(entry).__name__}")
    if unknown := sorted(set(entry) - set(allowed)):
        raise ValueError(f"unknown {what} keys {unknown}; expected {sorted(allowed)}")
    return entry
