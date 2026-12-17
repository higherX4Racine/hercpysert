## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate records from several sources into one record per key."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .merger import Merger
from .text import clean, is_blank
from .typedefs import Conflict, Key, Record


class Consolidator(Merger):
    r"""Fold records from several sources into one record per key.

    Values are merged with the rules Consolidator inherits from
    :class:`Merger`, the same rules Upsert uses to merge them into stored rows.

    Every string value, key fields included, is stripped of leading and
    trailing whitespace first, and the stripped value is the one kept, so
    ``" Ann "`` becomes ``"Ann"``. A value that is then ``None`` or ``""``
    is blank: it carries no information and is skipped.

    Parameters
    ----------
    inspector: Inspector
        Describes the model whose records are consolidated.
    field_settings: Mapping[str, FieldSettings] | None
        Settings for any of the model's key and unconstrained fields; the
        rest get the default ``FieldSettings()``. Invalid settings raise
        ``TypeError`` or ``ValueError`` here, before any record is read.

    Attributes
    ----------
    inspector: Inspector
        The inspector passed in.
    field_settings: dict[str, FieldSettings]
        Settings for every key field and unconstrained field of the model.
    """

    def consolidate(
        self, records: Iterable[Record]
    ) -> tuple[dict[Key, Record], list[Record], list[Conflict]]:
        r"""Merge records in the order received; one record per key.

        Records whose keys are the same under their fields' comparers are
        merged. The merged record keeps the key values of the first record
        with that key.

        String values are stripped of leading and trailing whitespace, and
        blank values (``None``, or ``""`` after stripping) are skipped. A
        field's first non-blank value is kept as is; later values are merged
        in with :meth:`Merger.merge`, so records should arrive oldest-first.

        Returns
        -------
        tuple[dict[Key, Record], list[Record], list[Conflict]]
            The merged records, each holding its key fields, any carried
            primary keys the records supplied, and its consolidated
            unconstrained fields; the records rejected because a key field
            was blank; and the conflicts in Review fields and carried
            primary keys, each keyed like its merged record.
        """
        key_fields = self.inspector.key_fields
        fields = (*self.inspector.carried_keys, *self.inspector.unconstrained_fields)
        merged: dict[Key, Record] = {}  # by compared key
        rejected: list[Record] = []
        conflicts: list[Conflict] = []
        for record in records:
            key = self.key_for(record)
            if key is None:
                rejected.append(record)
                continue

            compared = self.compared_key(key)
            target = merged.get(compared)
            if target is None:
                target = merged[compared] = dict(zip(key_fields, key))

            for field in fields:
                value = clean(record.get(field))
                if is_blank(value):
                    continue
                older = target.get(field)
                if self.conflicts(field, older, value):
                    conflicts.append(
                        (tuple(target[f] for f in key_fields), field, older, value)
                    )
                target[field] = self.merge(field, older, value)

        consolidated = {tuple(r[f] for f in key_fields): r for r in merged.values()}
        return consolidated, rejected, conflicts

    def key_for(self, row: Record) -> Key | None:
        r"""The row's key as a tuple, or None if it can't identify a record.

        String values are stripped of leading and trailing whitespace first,
        so ``" A1"`` and ``"A1"`` give the same key. A blank value (``None``,
        or ``""`` after stripping) in a nullable key field becomes ``None``
        and is part of the key. A blank value in any other key field, or a key whose values
        are all blank, means the row can't be identified.
        """
        key: list[Any] = []
        for f in self.inspector.key_fields:
            value = clean(row.get(f))
            if is_blank(value):
                if f not in self.inspector.nullable_key_fields:
                    return None
                value = None
            key.append(value)
        return None if all(v is None for v in key) else tuple(key)

    def compared_key(self, key: Key) -> Key:
        r"""``key`` with each value in the form its field's comparer gives it."""
        return tuple(self.compare(f, v) for f, v in zip(self.inspector.key_fields, key))
