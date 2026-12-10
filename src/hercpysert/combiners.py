## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Ready-made combiners: functions that merge an older and a newer value.

:meth:`~hercpysert.Merger.merge` calls a field's combiner as
``combiner(old, new)``: the Consolidator each time a later record has a value
for that field, and Upsert with a stored value and an incoming one. A field's
first value is stored as is, and blank values (``None`` or ``""``) never reach
a combiner.

Any ``(old, new) -> value`` callable works as a combiner; these classes cover
the common cases. Each is an immutable callable object, so one instance can be
shared by several fields and Consolidators.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Overwrite:
    r"""The newer value wins. This is the default for every field."""

    def __call__(self, old: Any, new: Any) -> Any:  # pylint: disable=unused-argument
        return new


@dataclass(frozen=True, slots=True)
class Ignore:
    r"""The older value wins, so a field keeps its first non-blank value."""

    def __call__(self, old: Any, new: Any) -> Any:  # pylint: disable=unused-argument
        return old


@dataclass(frozen=True, slots=True)
class Review:
    r"""The older value wins, and a differing newer value is reported.

    Use Review for a field whose disagreements a person should settle. Like
    :class:`Ignore`, it keeps the older value: within a batch, the first
    record's; against the database, the stored one. Unlike Ignore, each
    newer value that differs under the field's comparer is listed in
    ``UpdateResult.conflicts`` as ``(key, field, kept, reported)``.
    """

    def __call__(self, old: Any, new: Any) -> Any:  # pylint: disable=unused-argument
        return old


@dataclass(frozen=True, slots=True)
class Add:
    r"""Sum the values with ``+``, for example to total counts across files."""

    def __call__(self, old: Any, new: Any) -> Any:
        return old + new


@dataclass(frozen=True, slots=True)
class LogicalOr:
    r"""True if either value is truthy, so a flag stays set once it is set."""

    def __call__(self, old: Any, new: Any) -> bool:
        return bool(old) or bool(new)


@dataclass(frozen=True, slots=True)
class Greatest:
    r"""Keep the larger value, for example the latest of several dates."""

    def __call__(self, old: Any, new: Any) -> Any:
        return max(old, new)


@dataclass(frozen=True, slots=True)
class Least:
    r"""Keep the smaller value, for example the earliest of several dates."""

    def __call__(self, old: Any, new: Any) -> Any:
        return min(old, new)


@dataclass(frozen=True, slots=True)
class Concatenate:
    r"""Join the values as text, older first.

    Parameters
    ----------
    separator: str
        Placed between the older and the newer value.
    """

    separator: str = ""

    def __call__(self, old: Any, new: Any) -> str:
        return f"{old}{self.separator}{new}"
