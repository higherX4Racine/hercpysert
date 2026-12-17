## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Send many keys to the database at once, to find which ones it holds.

Upsert, ReferenceCheck and Lookups each send a batch's keys to the database as
a derived table, one ``SELECT`` per key joined by ``UNION ALL``. A
:class:`Batching` says how many keys one such query may hold, and
:func:`numbered_keys` builds the table.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Integer, Subquery, literal, select, union_all
from sqlalchemy.orm import Session
from sqlalchemy.types import TypeEngine


@dataclass(frozen=True)
class Batching:
    r"""How big one lookup query may be.

    Each key costs one bound parameter for its position and one for each of
    its values, and one ``SELECT`` in a ``UNION ALL``. Choose limits at or
    below your database's; smaller ones make more, smaller queries.

    Parameters
    ----------
    max_parameters: int
        The most bound parameters one query may use.
    max_keys: int | None
        The most keys, and so ``SELECT``\ s joined by ``UNION ALL``, one query
        may hold; None for no limit besides ``max_parameters``.

    Raises
    ------
    ValueError
        If a limit is less than 1.
    """

    max_parameters: int
    max_keys: int | None = None

    def __post_init__(self) -> None:
        if self.max_parameters < 1 or (self.max_keys is not None and self.max_keys < 1):
            raise ValueError(f"batching limits must be at least 1: {self}")

    def keys_per_query(self, width: int) -> int:
        r"""How many keys of ``width`` values fit in one query; always at least 1."""
        fit = self.max_parameters // (width + 1)
        if self.max_keys is not None:
            fit = min(fit, self.max_keys)
        return max(1, fit)

    @classmethod
    def from_database(cls, session: Session) -> Batching:
        r"""The limits of the database ``session`` is connected to, read from it.

        SQLite reports its limits on bound parameters and on ``SELECT``\ s
        joined by ``UNION ALL`` at run time, through Python's ``sqlite3``
        driver. Other databases don't, so for them pass a Batching to the
        class that needs one.

        Raises
        ------
        ValueError
            If the database's limits can't be read.
        """
        connection = session.connection()
        driver_connection = connection.connection.dbapi_connection
        if not isinstance(driver_connection, sqlite3.Connection):
            raise ValueError(
                f"can't read query limits from a {connection.dialect.name} database; "
                "pass batching=Batching(max_parameters=..., max_keys=...) for it"
            )
        return cls(
            max_parameters=driver_connection.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER),
            max_keys=driver_connection.getlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT),
        )

    @classmethod
    def resolve(cls, batching: Batching | None, session: Session) -> Batching:
        r"""``batching`` if given, otherwise :meth:`from_database`."""
        return batching if batching is not None else cls.from_database(session)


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
