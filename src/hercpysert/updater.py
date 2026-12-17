## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate incoming records and write them to the database in one step."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import DeclarativeBase, Session

from .catalog import COMBINERS, COMPARERS, Catalog
from .consolidate import Consolidator
from .field_settings import FieldSettings, field_settings_from_dict
from .inspector import Inspector
from .key_table import Batching
from .lookups import Lookup, Lookups
from .plain_data import check_entry
from .typedefs import Combiner, Comparer, Record
from .update_result import UpdateResult
from .upsert import Upsert


@dataclass
class Updater:
    r"""Fill fields by lookups, run a Consolidator over the records, then apply an Upsert.

    The caller decides the order of the records (oldest first) and owns the
    transaction: ``run`` neither sorts nor commits.

    Parameters
    ----------
    consolidator: Consolidator
        Folds the incoming records into one record per key.
    upsert: Upsert
        Writes the consolidated records to the database.
    lookups: Lookups | None
        Fills fields from stored rows before the records are consolidated,
        since a filled field may be part of the key; None for no lookups.
    """

    consolidator: Consolidator
    upsert: Upsert
    lookups: Lookups | None = None

    def __post_init__(self) -> None:
        consolidated = self.consolidator.inspector.model
        written = self.upsert.inspector.model
        if consolidated is not written:
            raise ValueError(
                f"Consolidator is for {consolidated.__name__} "
                f"but Upsert is for {written.__name__}"
            )
        if self.lookups is not None and self.lookups.inspector.model is not written:
            raise ValueError(
                f"Lookups are for {self.lookups.inspector.model.__name__} "
                f"but Upsert is for {written.__name__}"
            )
        if self.consolidator.field_settings != self.upsert.field_settings:
            raise ValueError(
                f"Consolidator and Upsert for {consolidated.__name__} "
                "have different field settings"
            )

    @classmethod
    def for_model(  # pylint: disable=too-many-arguments  # one per setting of the parts
        cls,
        model: type[DeclarativeBase],
        field_settings: Mapping[str, FieldSettings] | None = None,
        defaults: Record | None = None,
        *,
        batching: Batching | None = None,
        check_references: bool = True,
        lookups: Sequence[Lookup] = (),
    ) -> Updater:
        r"""Build an Updater whose parts share one Inspector of ``model``.

        ``lookups`` become a :class:`~hercpysert.Lookups`; the other arguments
        after ``model`` are passed on to the Consolidator and the Upsert. See
        :class:`Upsert` for what each does.
        """
        inspector = Inspector(model)
        return cls(
            Consolidator(inspector, field_settings),
            Upsert(
                inspector,
                field_settings,
                defaults,
                batching=batching,
                check_references=check_references,
            ),
            Lookups(inspector, lookups, batching) if lookups else None,
        )

    @classmethod
    def from_dict(
        cls,
        model: type[DeclarativeBase],
        entry: Mapping[str, Any],
        combiners: Catalog[Combiner] = COMBINERS,
        comparers: Catalog[Comparer] = COMPARERS,
    ) -> Updater:
        r"""Build an Updater from plain data, such as a model's entry in a JSON file.

        ``entry`` may have any of :meth:`for_model`'s settings: a
        ``"field_settings"`` mapping read by
        :func:`~hercpysert.field_settings.field_settings_from_dict`, a
        ``"defaults"`` record, a ``"batching"`` mapping of :class:`Batching
        <hercpysert.Batching>`'s arguments, ``"check_references"``, and
        ``"lookups"``, a list of entries read by :meth:`Lookup.from_dict
        <hercpysert.Lookup.from_dict>` that name attributes of ``model``'s
        sibling models as ``"Model.field"``::

            Updater.from_dict(Section, {
                "field_settings": {"end_date": {"combiner": "Greatest"}},
                "defaults": {"sped": False},
                "lookups": [
                    {"field": "course_id", "match": "Course.number",
                     "result": "Course.id", "source": "course_number"},
                ],
            })

        Parameters
        ----------
        model: type[DeclarativeBase]
            The model to update.
        entry: Mapping[str, Any]
            The settings as plain data.
        combiners: Catalog[Combiner]
            Where combiner names are looked up.
        comparers: Catalog[Comparer]
            Where comparer names are looked up.

        Raises
        ------
        TypeError
            If a value has the wrong shape.
        ValueError
            If ``entry`` has an unknown key, or a setting is wrong for
            ``model``. The error's notes say where in ``entry`` it is.
        """
        entry = check_entry(
            "Updater settings",
            entry,
            "field_settings",
            "defaults",
            "batching",
            "check_references",
            "lookups",
        )
        settings = field_settings_from_dict(entry.get("field_settings", {}), combiners, comparers)
        lookups = []
        for index, lookup in enumerate(entry.get("lookups", [])):
            try:
                lookups.append(Lookup.from_dict(model, lookup))
            except (TypeError, ValueError) as err:
                err.add_note(f"in lookups[{index}]")
                raise
        batching = None
        if "batching" in entry:
            try:
                limits = check_entry("batching", entry["batching"], "max_parameters", "max_keys")
                batching = Batching(**limits)
            except (TypeError, ValueError) as err:
                err.add_note("in batching")
                raise
        return cls.for_model(
            model,
            settings or None,
            entry.get("defaults"),
            batching=batching,
            check_references=entry.get("check_references", True),
            lookups=lookups,
        )

    def run(self, session: Session, records: Iterable[Record]) -> UpdateResult:
        r"""Fill ``records``' lookup fields, consolidate them in the order given, and apply them.

        ``rejected`` lists, in this order: the records a lookup couldn't fill,
        the records no key could be read from, and the records the Upsert
        rejected. Likewise, conflicts within the batch come before conflicts
        with stored rows.
        """
        unfilled: list[tuple[Record, str]] = []
        if self.lookups is not None:
            records, unfilled = self.lookups.apply(session, records)
        merged, unkeyed, conflicts = self.consolidator.consolidate(records)
        result = self.upsert.apply(session, merged)
        result.rejected[:0] = [*unfilled, *((record, "no usable key") for record in unkeyed)]
        result.conflicts[:0] = conflicts
        return result
