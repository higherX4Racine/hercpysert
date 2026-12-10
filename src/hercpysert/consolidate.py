## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate records from several sources into one record per key."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .inspector import Inspector
from .text import clean, is_blank
from .typedefs import Combiner, FieldNames, Key, Record


def replace(old: Any, new: Any) -> Any:
    r"""Default combiner: the newer value wins."""
    return new


class Consolidator:
    r"""Fold records from several sources into one record per key.

    Parameters
    ----------
    inspector: Inspector
        Describes the model whose records are consolidated.
    combiners: dict[str, Combiner] | None
        Maps target fields to ``(old, new) -> value`` functions. Entries for
        fields that aren't targets are dropped (listed in ``ignored``);
        targets with no entry get ``replace``.

    Attributes
    ----------
    inspector: Inspector
        The inspector passed in.
    combiners: dict[str, Combiner]
        One combiner for every unconstrained field of the model.
    ignored: FieldNames
        Names given in ``combiners`` that aren't unconstrained fields.
    """

    def __init__(
        self, inspector: Inspector, combiners: dict[str, Combiner] | None = None
    ) -> None:
        self.inspector = inspector
        self._nullable_key_fields = frozenset(inspector.nullable_unique_fields)
        targets = inspector.unconstrained_fields
        given = dict(combiners or {})
        self.ignored: FieldNames = tuple(sorted(set(given) - set(targets)))
        self.combiners: dict[str, Combiner] = {
            f: given.get(f, replace) for f in targets
        }

    def consolidate(
        self, records: Iterable[Record]
    ) -> tuple[dict[Key, Record], list[Record]]:
        r"""Merge records in the order received; one record per key.

        Blank values are skipped. A field's first non-blank value is stored
        as is; later values are merged in with that field's combiner, so
        records should arrive oldest-first.

        Returns
        -------
        tuple[dict[Key, Record], list[Record]]
            The merged records, each holding its key fields and consolidated
            targets, and the records rejected because a key field was blank.
        """
        merged: dict[Key, Record] = {}
        rejected: list[Record] = []
        for record in records:

            key = self.key_for(record)
            if key is None:
                rejected.append(record)
                continue

            target = merged.get(key)
            if target is None:
                target = merged[key] = dict(zip(self.inspector.key_fields, key))

            for field, combine in self.combiners.items():
                value = clean(record.get(field))
                if is_blank(value):
                    continue
                target[field] = (
                    combine(target[field], value) if field in target else value
                )
        return merged, rejected

    def key_for(self, row: Record) -> Key | None:
        r"""The row's key as a tuple, or None if it can't identify a record.

        A blank value in a nullable key field becomes ``None`` and is part of
        the key. A blank value in any other key field, or a key whose values
        are all blank, means the row can't be identified.
        """
        key: list[Any] = []
        for f in self.inspector.key_fields:
            value = clean(row.get(f))
            if is_blank(value):
                if f not in self._nullable_key_fields:
                    return None
                value = None
            key.append(value)
        return None if all(v is None for v in key) else tuple(key)
