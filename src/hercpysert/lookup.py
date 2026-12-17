## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Send many keys to the database at once, to find which ones it holds."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Integer, Subquery, literal, select, union_all
from sqlalchemy.types import TypeEngine

MAX_KEYS_PER_LOOKUP = 500
r"""SQLite's default limit on the SELECTs joined by one UNION ALL."""


def keys_per_lookup(chunk_size: int, width: int) -> int:
    r"""How many keys of ``width`` values fit in one lookup of about ``chunk_size`` parameters.

    Each key costs one parameter for its position and one for each value.
    The result is at least 1 and at most :data:`MAX_KEYS_PER_LOOKUP`.
    """
    return max(1, min(MAX_KEYS_PER_LOOKUP, chunk_size // (width + 1)))


def numbered_keys(keys: Sequence[Sequence[Any]], types: Sequence[TypeEngine[Any]]) -> Subquery:
    r"""A derived table with one row per key: its position ``i`` and its values ``k0``, ``k1``...

    Each value is bound with the type at its position, so SQLAlchemy converts
    it the way it converts that column's values. Values aren't CAST in SQL:
    SQLite, for one, would turn a date into a number. Join the table to a
    stored one and select ``i`` to learn which keys match: keys come back by
    position, not by value, because the database may store a value
    differently from how it was sent.
    """
    rows = [
        select(
            literal(i, Integer).label("i"),
            *(literal(v, t).label(f"k{n}") for n, (v, t) in enumerate(zip(key, types))),
        )
        for i, key in enumerate(keys)
    ]
    table = rows[0] if len(rows) == 1 else union_all(*rows)
    return table.subquery("requested")
