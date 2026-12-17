## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Insert new records and merge changed fields into existing rows."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from itertools import batched
from typing import Any

from sqlalchemy import ColumnElement, Subquery, and_, insert, select, update
from sqlalchemy.orm import Session

from .field_settings import FieldSettings
from .inspector import Inspector
from .key_table import Batching, numbered_keys
from .merger import Merger
from .references import ReferenceCheck
from .text import is_blank
from .typedefs import Key, NullPattern, Record
from .update_result import UpdateResult

__all__ = [
    "AMBIGUOUS_KEY",
    "SHARED_PRIMARY_KEY",
    "SHARED_ROW",
    "TAKEN_PRIMARY_KEY",
    "Upsert",
]

AMBIGUOUS_KEY = "key matches more than one existing row"
SHARED_ROW = "matches the same stored row as another record"
TAKEN_PRIMARY_KEY = "primary key belongs to another stored row"
SHARED_PRIMARY_KEY = "primary key is shared with another new record"


class Upsert(Merger):
    r"""Merge a Consolidator's output into the database.

    The database decides which stored row, if any, each consolidated record
    belongs to: the keys are sent to it and joined to the model's table, so
    its own collation and type rules do the matching. A NULL in a nullable
    unique field is part of the key and matches a stored NULL. New keys are
    bulk-inserted.

    Upsert expects a Consolidator's output: it doesn't strip whitespace from
    the values it is given, as the Consolidator does. Stored values are never
    cleaned, but a stored ``""`` counts as blank, so any incoming value fills
    it.

    For an existing row, each field's stored value is treated as older than
    the incoming one and the two are merged with :meth:`Merger.merge`, the
    rule the Consolidator used. The result is written only if
    :meth:`Merger.compare` says it differs from the stored value. Loading
    several batches one run at a time therefore gives the same rows as
    loading them in one run, as long as no record is loaded twice: ``Add``
    and ``Concatenate`` would count it again.

    A record whose foreign key points at a row that isn't stored is rejected
    before anything is written, with a reason such as ``no Member with id 7``
    (see :class:`~hercpysert.references.ReferenceCheck`). Pass
    ``check_references=False`` to leave that to the database instead.

    A carried primary key (see :attr:`Inspector.carried_keys`) that a record
    supplies is inserted with a new row. It is never written to a stored row:
    a differing value is reported as a conflict instead. A new row is
    rejected if its supplied primary key belongs to a stored row, or to
    another new row. On databases with sequences, such as PostgreSQL,
    inserting supplied keys doesn't advance the sequence, so rows inserted
    later without a key may be given one that is already taken.

    Parameters
    ----------
    inspector: Inspector
        Describes the model whose table(s) are written.
    field_settings: Mapping[str, FieldSettings] | None
        Settings for the model's fields. Pass the Consolidator's settings.
    defaults: Record | None
        Values for unconstrained fields of new rows that the records lack.
    batching: Batching | None
        How big each lookup query may be; None to read the limits from the
        database when the batch runs (see :meth:`Batching.from_database`).
    check_references: bool
        Whether to reject records whose foreign keys point at missing rows.

    Attributes
    ----------
    inspector: Inspector
        The inspector passed in.
    field_settings: dict[str, FieldSettings]
        Settings for every key field and unconstrained field of the model.
    defaults: Record
        The defaults passed in.
    batching: Batching | None
        The batching passed in.
    reference_check: ReferenceCheck | None
        Checks the model's foreign keys, or None if ``check_references`` is False.
    """

    def __init__(
        self,
        inspector: Inspector,
        field_settings: Mapping[str, FieldSettings] | None = None,
        defaults: Record | None = None,
        *,
        batching: Batching | None = None,
        check_references: bool = True,
    ) -> None:
        super().__init__(inspector, field_settings)
        self.defaults: Record = dict(defaults or {})
        self.batching = batching
        self.reference_check = (
            ReferenceCheck(inspector.references, batching) if check_references else None
        )

        if unknown := set(self.defaults) - set(inspector.unconstrained_fields):
            raise ValueError(
                f"defaults name fields that {inspector.model.__name__} can't update: "
                f"{sorted(unknown)}"
            )

    def apply(
        self,
        session: Session,
        consolidated: Mapping[Key, Record],
        result: UpdateResult | None = None,
    ) -> UpdateResult:
        r"""Insert records whose keys are new; merge the rest into stored rows.

        ``consolidated`` is the first value returned by
        ``Consolidator.consolidate``. What the Upsert does is added to
        ``result``, after anything already in it, and ``result`` is returned;
        a new UpdateResult is made if none is given. A record is rejected if a foreign key
        points at a row that isn't stored, if its key matches several stored
        rows, if it matches the same stored row as another record, or if it is
        new and its supplied primary key is taken. Nothing is committed: that
        is up to the caller.
        """
        result = UpdateResult() if result is None else result
        consolidated = self._without_dangling_references(session, consolidated, result)
        existing, conflicts = self._fetch_existing(session, list(consolidated))
        new_rows: list[tuple[Key, Record]] = []
        update_rows: list[Record] = []

        for key, record in consolidated.items():
            if key in conflicts:
                result.rejected.append((key, conflicts[key]))
                continue

            current = existing.get(key)
            if current is None:
                row = {**self.defaults, **record}
                if missing := [f for f in self.inspector.required_fields if f not in row]:
                    result.rejected.append((key, f"new row missing {missing}"))
                    continue
                new_rows.append((key, row))
            else:
                diff = self._merged_changes(key, current, record, result)
                if diff:
                    result.changes.extend((key, f, current[f], v) for f, v in diff.items())
                    pk = {p: current[p] for p in self.inspector.primary_keys}
                    update_rows.append({**pk, **diff})

        new_rows = self._free_primary_keys(session, new_rows, result)
        result.added.extend(key for key, _ in new_rows)
        if new_rows:
            session.execute(insert(self.inspector.model), [row for _, row in new_rows])
        if update_rows:
            session.execute(update(self.inspector.model), update_rows)
        return result

    def _without_dangling_references(
        self, session: Session, consolidated: Mapping[Key, Record], result: UpdateResult
    ) -> Mapping[Key, Record]:
        r"""The records whose foreign keys all point at stored rows; the rest are rejected."""
        if self.reference_check is None:
            return consolidated
        dangling = self.reference_check.problems(session, consolidated)
        result.rejected.extend(dangling.items())
        return {key: record for key, record in consolidated.items() if key not in dangling}

    def _merged_changes(
        self, key: Key, stored: Record, incoming: Record, result: UpdateResult
    ) -> Record:
        r"""The merged value of each field whose merge changed its stored value.

        Conflicts in Review fields and carried primary keys are added to
        ``result``. Carried primary keys are never changed.
        """
        for field in self.inspector.carried_keys:
            if field in incoming and self.conflicts(field, stored[field], incoming[field]):
                result.conflicts.append((key, field, stored[field], incoming[field]))

        changes: Record = {}
        for field in self.inspector.unconstrained_fields:
            if field not in incoming:
                continue
            if self.conflicts(field, stored[field], incoming[field]):
                result.conflicts.append((key, field, stored[field], incoming[field]))
            merged = self.merge(field, stored[field], incoming[field])
            if self.compare(field, merged) != self.compare(field, stored[field]):
                changes[field] = merged
        return changes

    def _free_primary_keys(
        self, session: Session, candidates: list[tuple[Key, Record]], result: UpdateResult
    ) -> list[tuple[Key, Record]]:
        r"""The new rows whose supplied primary keys are free; the rest are rejected.

        Rows that don't supply every primary key are left to the database.
        """
        primary_keys = self.inspector.primary_keys
        by_value: dict[tuple[Any, ...], list[int]] = defaultdict(list)
        for index, (_, row) in enumerate(candidates):
            value = tuple(row.get(p) for p in primary_keys)
            if self.inspector.carried_keys and not any(is_blank(v) for v in value):
                by_value[value].append(index)

        reasons: dict[int, str] = {}
        for indexes in by_value.values():
            if len(indexes) > 1:
                reasons.update(dict.fromkeys(indexes, SHARED_PRIMARY_KEY))
        for value in self._stored_primary_keys(session, list(by_value)):
            for index in by_value[value]:
                reasons.setdefault(index, TAKEN_PRIMARY_KEY)

        result.rejected.extend((candidates[i][0], reasons[i]) for i in sorted(reasons))
        return [c for i, c in enumerate(candidates) if i not in reasons]

    def _stored_primary_keys(
        self, session: Session, values: Sequence[tuple[Any, ...]]
    ) -> Iterator[tuple[Any, ...]]:
        r"""Those of ``values`` that some stored row already has as its primary key.

        The lookup uses :attr:`Inspector.primary_key_columns`, which belong to
        the root table in joined inheritance, so a key held by a row of another
        subclass counts as taken.
        """
        fields = list(self.inspector.primary_keys)
        columns = self.inspector.primary_key_columns
        pattern = (False,) * len(fields)
        per_lookup = Batching.resolve(self.batching, session).keys_per_query(len(fields))
        for chunk in batched(values, per_lookup):
            requested = self._key_table(fields, pattern, chunk)
            criteria = and_(*(c == requested.c[f"k{n}"] for n, c in enumerate(columns)))
            query = select(requested.c.i).join_from(requested, columns[0].table, criteria)
            for (index,) in session.execute(query):
                yield chunk[index]

    def _fetch_existing(
        self, session: Session, keys: Sequence[Key]
    ) -> tuple[dict[Key, Record], dict[Key, str]]:
        r"""Stored rows by requested key, and the keys that must be rejected."""
        # NULL never equals NULL, so each pattern of NULL key fields gets its own join
        by_pattern: dict[NullPattern, list[Key]] = defaultdict(list)
        for key in keys:
            by_pattern[tuple(v is None for v in key)].append(key)

        batching = Batching.resolve(self.batching, session)
        matches: dict[Key, list[Record]] = defaultdict(list)
        for pattern, group in by_pattern.items():
            value_fields = [f for f, null in zip(self.inspector.key_fields, pattern) if not null]
            rows_per_lookup = batching.keys_per_query(len(value_fields))
            for chunk in batched(group, rows_per_lookup):
                for index, row in self._lookup(session, value_fields, pattern, chunk):
                    matches[chunk[index]].append(row)

        return self._sort_matches(matches)

    def _lookup(
        self,
        session: Session,
        value_fields: list[str],
        pattern: NullPattern,
        chunk: Sequence[Key],
    ) -> Iterator[tuple[int, Record]]:
        r"""Join one chunk of keys to the table; yield each match by key position."""
        inspector = self.inspector
        names = list(
            dict.fromkeys(
                (*inspector.primary_keys, *inspector.key_fields, *inspector.unconstrained_fields)
            )
        )
        requested = self._key_table(value_fields, pattern, chunk)
        query = select(requested.c.i, *(getattr(inspector.model, n) for n in names)).join_from(
            requested, inspector.model, self._join_criteria(requested, value_fields, pattern)
        )
        for index, *values in session.execute(query):
            yield index, dict(zip(names, values))

    def _key_table(
        self, value_fields: list[str], pattern: NullPattern, chunk: Sequence[Key]
    ) -> Subquery:
        r"""The chunk's keys as :func:`~hercpysert.key_table.numbered_keys`, without NULL fields."""
        types = [self.inspector.column_type(f) for f in value_fields]
        values = [[v for v, null in zip(key, pattern) if not null] for key in chunk]
        return numbered_keys(values, types)

    def _join_criteria(
        self, requested: Subquery, value_fields: list[str], pattern: NullPattern
    ) -> ColumnElement[bool]:
        model, key_fields = self.inspector.model, self.inspector.key_fields
        equal = [getattr(model, f) == requested.c[f"k{n}"] for n, f in enumerate(value_fields)]
        is_null = [getattr(model, f).is_(None) for f, null in zip(key_fields, pattern) if null]
        return and_(*equal, *is_null)

    def _sort_matches(
        self, matches: Mapping[Key, list[Record]]
    ) -> tuple[dict[Key, Record], dict[Key, str]]:
        r"""Keep keys with exactly one row to themselves; reject the others."""
        primary_keys = self.inspector.primary_keys
        conflicts: dict[Key, str] = {}
        claimed: dict[tuple[Any, ...], list[Key]] = defaultdict(list)
        for key, rows in matches.items():
            if len(rows) > 1:
                conflicts[key] = AMBIGUOUS_KEY
            for row in rows:
                claimed[tuple(row[p] for p in primary_keys)].append(key)

        for keys in claimed.values():
            if len(keys) > 1:
                for key in keys:
                    conflicts.setdefault(key, SHARED_ROW)

        existing = {key: rows[0] for key, rows in matches.items() if key not in conflicts}
        return existing, conflicts
