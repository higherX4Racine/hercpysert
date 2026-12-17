## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Reject records whose foreign keys point at rows that aren't stored."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from itertools import batched
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from .inspector import Reference
from .key_table import Batching, numbered_keys
from .text import is_blank
from .typedefs import Key, Record


class ReferenceCheck:  # pylint: disable=too-few-public-methods  # one job, one method
    r"""Find the records whose foreign keys point at rows that aren't stored.

    Each reference's values are sent to the database and joined to the
    columns they point at, so the database's own collation and type rules
    decide what matches, as they do when Upsert matches keys. A foreign key
    is checked only when a record has a non-blank value for every one of its
    fields: a blank value isn't written, and a foreign key with a NULL in it
    isn't enforced.

    A record can't refer to another record in the same batch, because that
    row isn't stored yet; load the tables a model refers to first.

    Parameters
    ----------
    references: Sequence[Reference]
        The foreign keys to check, usually :attr:`Inspector.references`.
    batching: Batching | None
        How big each lookup query may be; None to read the limits from the
        database when the batch runs (see :meth:`Batching.from_database`).
    """

    def __init__(
        self, references: Sequence[Reference], batching: Batching | None = None
    ) -> None:
        self.references = tuple(references)
        self.batching = batching

    def problems(self, session: Session, records: Mapping[Key, Record]) -> dict[Key, str]:
        r"""Why each record that refers to a missing row can't be written.

        Returns
        -------
        dict[Key, str]
            The keys of the records with missing references, in ``records``'
            order, each with a reason such as ``no Member with id 7``. A record
            with several missing references gets every reason, joined by
            ``"; "``.
        """
        reasons: dict[Key, list[str]] = defaultdict(list)
        for reference in self.references:
            for key, reason in self._missing(session, reference, records):
                reasons[key].append(reason)
        return {key: "; ".join(reasons[key]) for key in records if key in reasons}

    def _missing(
        self, session: Session, reference: Reference, records: Mapping[Key, Record]
    ) -> Iterator[tuple[Key, str]]:
        r"""Each record whose values for ``reference`` aren't stored, with the reason."""
        wanted: dict[tuple[Any, ...], list[Key]] = defaultdict(list)
        for key, record in records.items():
            values = tuple(record.get(f) for f in reference.fields)
            if not any(is_blank(v) for v in values):
                wanted[values].append(key)

        stored = set(self._stored(session, reference, list(wanted)))
        for values, keys in wanted.items():
            if values not in stored:
                reason = reference.describe_missing(values)
                for key in keys:
                    yield key, reason

    def _stored(
        self, session: Session, reference: Reference, values: Sequence[tuple[Any, ...]]
    ) -> Iterator[tuple[Any, ...]]:
        r"""Those of ``values`` that some stored row has in ``reference.columns``."""
        columns = reference.columns
        types = [c.type for c in columns]
        per_query = Batching.resolve(self.batching, session).keys_per_query(len(columns))
        for chunk in batched(values, per_query):
            requested = numbered_keys(chunk, types)
            criteria = and_(*(c == requested.c[f"k{n}"] for n, c in enumerate(columns)))
            query = (
                select(requested.c.i)
                .join_from(requested, columns[0].table, criteria)
                .distinct()
            )
            for (index,) in session.execute(query):
                yield chunk[index]
