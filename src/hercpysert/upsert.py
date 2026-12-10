## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Insert new records and merge changed fields into existing rows."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping

from sqlalchemy import ColumnElement, and_, insert, select, tuple_, update
from sqlalchemy.orm import Session

from .inspector import Inspector
from .typedefs import Key, NullPattern, Record
from .update_result import UpdateResult


class Upsert:
    r"""Write a Consolidator's output to the database.

    Each consolidated record is matched to a stored row by its key. A NULL in
    a nullable unique field is part of the key and matches a NULL in the
    database. New keys are bulk-inserted; changed fields of existing rows are
    bulk-updated.

    Parameters
    ----------
    inspector: Inspector
        Describes the model whose table(s) are written.
    defaults: Record | None
        Values for unconstrained fields of new rows that the records lack.
    chunk_size: int
        Roughly how many bound parameters each lookup query uses.

    Attributes
    ----------
    inspector: Inspector
        The inspector passed in.
    defaults: Record
        The defaults passed in.
    """

    def __init__(
        self,
        inspector: Inspector,
        defaults: Record | None = None,
        chunk_size: int = 1000,
    ) -> None:
        self.inspector = inspector
        self.defaults: Record = dict(defaults or {})
        self.chunk_size = chunk_size

        if unknown := set(self.defaults) - set(inspector.unconstrained_fields):
            raise ValueError(
                f"defaults name fields that {inspector.model.__name__} can't update: "
                f"{sorted(unknown)}"
            )

    def apply(self, session: Session, consolidated: Mapping[Key, Record]) -> UpdateResult:
        r"""Insert records whose keys are new; update fields that changed.

        ``consolidated`` is the first value returned by
        ``Consolidator.consolidate``. Nothing is committed: that is up to the
        caller.
        """
        result = UpdateResult()
        existing, ambiguous = self._fetch_existing(session, consolidated)
        new_rows: list[Record] = []
        update_rows: list[Record] = []

        for key, record in consolidated.items():
            if key in ambiguous:
                result.rejected.append((key, "key matches more than one existing row"))
                continue

            current = existing.get(key)
            if current is None:
                row = {**self.defaults, **record}
                if missing := [f for f in self.inspector.required_fields if f not in row]:
                    result.rejected.append((key, f"new row missing {missing}"))
                    continue
                new_rows.append(row)
                result.added.append(key)
            else:
                diff = {
                    f: record[f]
                    for f in self.inspector.unconstrained_fields
                    if f in record and current[f] != record[f]
                }
                if diff:
                    result.changes.extend((key, f, current[f], v) for f, v in diff.items())
                    pk = {p: current[p] for p in self.inspector.primary_keys}
                    update_rows.append({**pk, **diff})

        if new_rows:
            session.execute(insert(self.inspector.model), new_rows)
        if update_rows:
            session.execute(update(self.inspector.model), update_rows)
        return result

    def _fetch_existing(
        self, session: Session, keys: Iterable[Key]
    ) -> tuple[dict[Key, Record], set[Key]]:
        r"""Load stored rows for ``keys``; also return keys matching several rows."""
        inspector = self.inspector
        names = dict.fromkeys(
            (*inspector.primary_keys, *inspector.key_fields, *inspector.unconstrained_fields)
        )
        columns = [getattr(inspector.model, n) for n in names]

        # NULL never matches IN, so query each pattern of NULL key fields separately
        by_pattern: dict[NullPattern, list[Key]] = defaultdict(list)
        for key in keys:
            by_pattern[tuple(v is None for v in key)].append(key)

        found: dict[Key, Record] = {}
        ambiguous: set[Key] = set()
        for pattern, group in by_pattern.items():
            for criteria in self._criteria(pattern, group):
                for row in session.execute(select(*columns).where(criteria)):
                    data = row._asdict()
                    key = tuple(data[f] for f in inspector.key_fields)
                    if key in found:
                        ambiguous.add(key)
                    found[key] = data
        return found, ambiguous

    def _criteria(
        self, pattern: NullPattern, keys: list[Key]
    ) -> Iterable[ColumnElement[bool]]:
        r"""WHERE clauses that together select every key in ``keys``.

        A Consolidator never produces a key that is NULL in every field, so
        ``value_cols`` always has at least one column.
        """
        model, key_fields = self.inspector.model, self.inspector.key_fields
        null_cols = [getattr(model, f) for f, null in zip(key_fields, pattern) if null]
        value_cols = [getattr(model, f) for f, null in zip(key_fields, pattern) if not null]
        is_null = [c.is_(None) for c in null_cols]
        values = [tuple(v for v, null in zip(k, pattern) if not null) for k in keys]
        size = max(1, self.chunk_size // len(value_cols))
        for i in range(0, len(values), size):
            chunk = values[i : i + size]
            if len(value_cols) == 1:
                match = value_cols[0].in_([v[0] for v in chunk])
            else:
                match = tuple_(*value_cols).in_(chunk)
            yield and_(match, *is_null)
