## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Ready-made comparers: functions that put a value into a comparable form.

Two values of a field count as the same when its comparer turns them into
equal forms. A :class:`~hercpysert.Consolidator` merges records whose
compared key values are equal, and an :class:`~hercpysert.Upsert` writes a
field only when the compared stored and incoming values differ.

A comparer takes one value rather than two, so its results can serve as
dictionary keys, and "the same" is always transitive. Every comparer here
passes ``None`` through unchanged.

Choose comparers to match the database you write to: ``CaseInsensitive``
belongs on keys whose collation ignores case, ``Rounded`` on columns whose
stored numbers come back less precise than they went in, and so on. Each
comparer lists the Python types it ``accepts``; a field's settings are
refused if its column's type isn't one of them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar


@dataclass(frozen=True, slots=True)
class Exact:
    r"""Compare values as they are. This is the default for every field."""

    accepts: ClassVar[tuple[type, ...]] = (object,)

    def __call__(self, value: Any) -> Any:
        return value


@dataclass(frozen=True, slots=True)
class CaseInsensitive:
    r"""Ignore letter case, for text columns with case-insensitive collations."""

    accepts: ClassVar[tuple[type, ...]] = (str,)

    def __call__(self, value: str | None) -> str | None:
        return None if value is None else value.casefold()


@dataclass(frozen=True, slots=True)
class Trimmed:
    r"""Ignore trailing spaces, for ``CHAR(n)`` columns that pad what they store."""

    accepts: ClassVar[tuple[type, ...]] = (str,)

    def __call__(self, value: str | None) -> str | None:
        return None if value is None else value.rstrip(" ")


@dataclass(frozen=True, slots=True)
class Rounded:
    r"""Compare numbers rounded to a fixed number of decimal places.

    Integers, floats and ``Decimal`` values that round to the same number are
    the same, so a ``float`` record matches the ``Decimal`` that a
    ``NUMERIC`` column returns, and a single-precision ``FLOAT`` column's
    rounding goes unnoticed.

    Parameters
    ----------
    places: int
        How many digits after the decimal point to keep.
    """

    accepts: ClassVar[tuple[type, ...]] = (int, float, Decimal)

    places: int = 6

    def __call__(self, value: float | Decimal | None) -> Decimal | None:
        if value is None:
            return None
        # str() keeps a float's shortest repr: Decimal(0.1) would be 0.1000000000000000055...
        number = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
        return round(number, self.places)


@dataclass(frozen=True, slots=True)
class UtcNaive:
    r"""Compare datetimes as naive UTC, for databases that drop time zones.

    An aware datetime is converted to UTC and stripped of its time zone; a
    naive one is assumed to be in UTC already.
    """

    accepts: ClassVar[tuple[type, ...]] = (datetime,)

    def __call__(self, value: datetime | None) -> datetime | None:
        if value is None or value.tzinfo is None:
            return value
        return value.astimezone(UTC).replace(tzinfo=None)
