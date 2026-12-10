## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate records from several sources into one record per key."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .field_settings import FieldSettings, resolve_field_settings
from .inspector import Inspector
from .text import clean, is_blank
from .typedefs import Key, Record


class Consolidator:
    r"""Fold records from several sources into one record per key.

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

    def __init__(
        self,
        inspector: Inspector,
        field_settings: Mapping[str, FieldSettings] | None = None,
    ) -> None:
        self.inspector = inspector
        self.field_settings = resolve_field_settings(inspector, field_settings)
        self._nullable_key_fields = frozenset(inspector.nullable_unique_fields)

    def consolidate(
        self, records: Iterable[Record]
    ) -> tuple[dict[Key, Record], list[Record]]:
        r"""Merge records in the order received; one record per key.

        Records whose keys are the same under their fields' comparers are
        merged. The merged record keeps the key values of the first record
        with that key.

        Blank values are skipped. A field's first non-blank value is stored
        as is; later values are merged in with that field's combiner, so
        records should arrive oldest-first.

        Returns
        -------
        tuple[dict[Key, Record], list[Record]]
            The merged records, each holding its key fields and consolidated
            unconstrained fields, and the records rejected because a key field
            was blank.
        """
        key_fields = self.inspector.key_fields
        merged: dict[Key, Record] = {}  # by compared key
        rejected: list[Record] = []
        for record in records:
            key = self.key_for(record)
            if key is None:
                rejected.append(record)
                continue

            compared = self.compared_key(key)
            target = merged.get(compared)
            if target is None:
                target = merged[compared] = dict(zip(key_fields, key))

            for field in self.inspector.unconstrained_fields:
                value = clean(record.get(field))
                if is_blank(value):
                    continue
                combine = self.field_settings[field].combiner
                target[field] = combine(target[field], value) if field in target else value

        return {tuple(r[f] for f in key_fields): r for r in merged.values()}, rejected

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

    def compared_key(self, key: Key) -> Key:
        r"""``key`` with each value in the form its field's comparer gives it."""
        return tuple(
            self.field_settings[f].comparer(v)
            for f, v in zip(self.inspector.key_fields, key)
        )
