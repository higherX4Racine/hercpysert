## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Fill fields by finding records' values in stored rows of other models.

A source file often names a related row by a natural key, such as a course
number, while the model stores the related row's primary key, such as
``course_id``. A :class:`Lookup` says how to translate one into the other,
and :class:`Lookups` applies several of them to a batch of records.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import DeclarativeBase, InstrumentedAttribute, Session

from .inspector import Inspector
from .key_table import Batching, numbered_keys
from .plain_data import check_entry
from .text import clean, is_blank
from .typedefs import Record
from .update_result import UpdateResult


def model_attribute(base: type[DeclarativeBase], dotted: str) -> InstrumentedAttribute[Any]:
    r"""The attribute that ``"Model.field"`` names, among the models mapped with ``base``.

    Raises
    ------
    ValueError
        If ``dotted`` isn't ``"Model.field"``, or no model or more than one
        has that name, or the model has no such field.
    """
    model_name, dot, name = dotted.partition(".")
    if not dot or not model_name or not name:
        raise ValueError(f"{dotted!r} isn't of the form 'Model.field'")
    models = [m.class_ for m in base.registry.mappers if m.class_.__name__ == model_name]
    if len(models) != 1:
        found = "no model" if not models else f"{len(models)} models"
        raise ValueError(f"{found} named {model_name!r}")
    attribute = getattr(models[0], name, None)
    if not isinstance(attribute, InstrumentedAttribute):
        raise ValueError(f"{model_name} has no field {name!r}")
    return attribute


@dataclass(frozen=True)
class Lookup:
    r"""Fill a field from the stored row whose ``match`` equals a record's value.

    A Section's ``course_id``, for example, can come from finding the
    record's ``course_number`` in ``Course.number`` and taking that row's
    ``Course.id``::

        Lookup("course_id", Course.number, Course.id, source="course_number")

    Attributes
    ----------
    field: str
        The model field to fill, such as ``"course_id"``.
    match: InstrumentedAttribute
        Where the record's value is looked for, such as ``Course.number``.
    result: InstrumentedAttribute
        What fills ``field``, such as ``Course.id``; on the same model as ``match``.
    source: str | None
        The record field whose value is looked up. None means ``field`` itself,
        whose value is then replaced. Another name needn't be a model field.
    """

    field: str
    match: InstrumentedAttribute[Any]
    result: InstrumentedAttribute[Any]
    source: str | None = None

    def __post_init__(self) -> None:
        if self.match.class_ is not self.result.class_:
            raise ValueError(
                f"a Lookup's match and result must be on one model, not "
                f"{self.match.class_.__name__}.{self.match.key} and "
                f"{self.result.class_.__name__}.{self.result.key}"
            )

    @property
    def reads(self) -> str:
        r"""The record field whose value is looked up."""
        return self.source or self.field

    @property
    def target(self) -> str:
        r"""The name of the model the value is looked up in."""
        return self.match.class_.__name__

    def describe_missing(self, value: Any) -> str:
        r"""Say that no stored row matches ``value``, such as ``no Course with number 'M1'``."""
        return f"no {self.target} with {self.match.key} {value!r}"

    def describe_ambiguous(self, value: Any) -> str:
        r"""Say that several stored rows match ``value`` with different results."""
        return f"more than one {self.target} with {self.match.key} {value!r}"

    @classmethod
    def from_dict(cls, base: type[DeclarativeBase], entry: Mapping[str, Any]) -> Lookup:
        r"""Make a Lookup from plain data, naming attributes as ``"Model.field"``::

            Lookup.from_dict(Base, {
                "field": "course_id",
                "match": "Course.number",
                "result": "Course.id",
                "source": "course_number",
            })

        ``base`` is the declarative base whose models the names are found among.
        ``"source"`` may be left out.
        """
        entry = check_entry("lookup", entry, "field", "match", "result", "source")
        if missing := sorted({"field", "match", "result"} - set(entry)):
            raise ValueError(f"a lookup needs {missing}")
        return cls(
            entry["field"],
            model_attribute(base, entry["match"]),
            model_attribute(base, entry["result"]),
            entry.get("source"),
        )


class Outcomes:  # pylint: disable=too-few-public-methods  # one job, one method
    r"""What each looked-up value of one Lookup turned into.

    Parameters
    ----------
    lookup: Lookup
        The lookup whose values these are.
    results: Mapping[Any, list[Any]]
        Each value looked up, and the distinct results stored rows gave it.
    """

    def __init__(self, lookup: Lookup, results: Mapping[Any, list[Any]]) -> None:
        self.lookup = lookup
        self._results = results

    def resolve(self, value: Any) -> tuple[Any, str | None]:
        r"""What fills the field for ``value``, or None with the reason it can't be filled."""
        results = self._results.get(value, [])
        if not results:
            return None, self.lookup.describe_missing(value)
        if len(results) > 1:
            return None, self.lookup.describe_ambiguous(value)
        return results[0], None


class Lookups:  # pylint: disable=too-few-public-methods  # one job, one method
    r"""Fill a model's fields from stored rows, for a whole batch of records at once.

    Lookups is a :class:`~hercpysert.screens.Screen`: an Updater calls it
    before consolidating, since a filled field may be part of the key.

    Each lookup's distinct values are sent to the database and joined to its
    ``match`` attribute, so the database's own collation and type rules
    decide what matches, as they do for keys and foreign keys. A record whose
    value matches no stored row, or matches several rows with different
    results, is rejected. String values are stripped of leading and trailing
    whitespace before they are looked up, and a blank value (``None``, or
    ``""`` after stripping) fills the field with None.

    Parameters
    ----------
    inspector: Inspector
        Describes the model whose fields are filled.
    lookups: Sequence[Lookup]
        The lookups to apply, in order.
    batching: Batching | None
        How big each lookup query may be; None to read the limits from the
        database when the batch runs (see :meth:`Batching.from_database`).

    Raises
    ------
    ValueError
        If a lookup fills a field the model doesn't have, or two lookups fill
        the same field.
    """

    def __init__(
        self,
        inspector: Inspector,
        lookups: Sequence[Lookup],
        batching: Batching | None = None,
    ) -> None:
        self.inspector = inspector
        self.lookups = tuple(lookups)
        self.batching = batching

        model = inspector.model.__name__
        fields = {*inspector.primary_keys, *inspector.key_fields, *inspector.unconstrained_fields}
        filled: set[str] = set()
        for lookup in self.lookups:
            if lookup.field not in fields:
                raise ValueError(f"a lookup fills {model}.{lookup.field}, which isn't a field")
            if lookup.field in filled:
                raise ValueError(f"two lookups fill {model}.{lookup.field}")
            filled.add(lookup.field)

    def __call__(
        self, session: Session, records: Iterable[Record], result: UpdateResult
    ) -> list[Record]:
        r"""Fill the lookups' fields in each record.

        Returns
        -------
        list[Record]
            The records with their fields filled, in the order given. Each
            record that couldn't be filled is added to ``result.rejected`` as
            given, with every reason joined by ``"; "``.
        """
        records = list(records)
        outcomes = [self._outcomes(session, lookup, records) for lookup in self.lookups]
        filled: list[Record] = []
        for record in records:
            translated = dict(record)
            reasons = []
            for outcome in outcomes:
                value = clean(record.get(outcome.lookup.reads))
                if is_blank(value):
                    translated[outcome.lookup.field] = None
                    continue
                translated[outcome.lookup.field], reason = outcome.resolve(value)
                if reason is not None:
                    reasons.append(reason)
            if reasons:
                result.rejected.append((record, "; ".join(reasons)))
            else:
                filled.append(translated)
        return filled

    def _outcomes(self, session: Session, lookup: Lookup, records: Sequence[Record]) -> Outcomes:
        r"""Look up every distinct non-blank value that ``records`` give ``lookup``."""
        values = list(
            dict.fromkeys(
                value
                for value in (clean(r.get(lookup.reads)) for r in records)
                if not is_blank(value)
            )
        )
        results: dict[Any, list[Any]] = defaultdict(list)
        for value, result in self._matches(session, lookup, values):
            results[value].append(result)
        return Outcomes(lookup, results)

    def _matches(
        self, session: Session, lookup: Lookup, values: Sequence[Any]
    ) -> Iterator[tuple[Any, Any]]:
        r"""Each of ``values`` with each distinct result a stored row gives it."""
        types = [lookup.match.expression.type]
        per_query = Batching.resolve(self.batching, session).keys_per_query(1)
        for chunk in batched(values, per_query):
            requested = numbered_keys([(v,) for v in chunk], types)
            query = (
                select(requested.c.i, lookup.result)
                .join_from(requested, lookup.match.class_, lookup.match == requested.c.k0)
                .distinct()
            )
            for index, result in session.execute(query):
                yield chunk[index], result
