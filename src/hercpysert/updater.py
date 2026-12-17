## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate incoming records and write them to the database in one step."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import DeclarativeBase, Session

from .catalog import COMBINERS, COMPARERS, Catalog
from .consolidate import Consolidator
from .field_settings import FieldSettings, field_settings_from_dict
from .inspector import Inspector
from .key_table import Batching
from .lookups import Lookup, Lookups
from .plain_data import check_entry
from .screens import Screen
from .typedefs import Combiner, Comparer, Record
from .update_result import UpdateResult
from .upsert import Upsert


@dataclass
class Updater:
    r"""Run screens over incoming records, consolidate them, then apply an Upsert.

    The caller decides the order of the records (oldest first) and owns the
    transaction: ``run`` neither sorts nor commits.

    Parameters
    ----------
    consolidator: Consolidator
        Folds the incoming records into one record per key.
    upsert: Upsert
        Writes the consolidated records to the database.
    screens: tuple[Screen, ...]
        Steps that check or change the records before they are consolidated,
        in order, such as a :class:`~hercpysert.Lookups`; see
        :class:`~hercpysert.screens.Screen`.
    """

    consolidator: Consolidator
    upsert: Upsert
    screens: tuple[Screen, ...] = field(default_factory=tuple)

    @property
    def model(self) -> type[DeclarativeBase]:
        r"""The model this Updater writes."""
        return self.upsert.inspector.model

    @property
    def needs(self) -> frozenset[type[Any]]:
        r"""The models whose stored rows this Updater reads while it runs.

        They are the models its foreign keys point at (see
        :attr:`Inspector.references`) and the models its
        :class:`~hercpysert.Lookups` search. Load them first, for example
        with a :class:`~hercpysert.Plan`. A reference to the model itself is
        included. Foreign keys count even when ``check_references`` is off,
        because the database may still enforce them. Other screens are
        opaque: name what they read in :attr:`Step.after
        <hercpysert.Step.after>`.
        """
        needed: set[type[Any]] = {
            reference.target_model
            for reference in self.upsert.inspector.references
            if reference.target_model is not None
        }
        for screen in self.screens:
            if isinstance(screen, Lookups):
                needed.update(lookup.match.class_ for lookup in screen.lookups)
        return frozenset(needed)

    def __post_init__(self) -> None:
        consolidated = self.consolidator.inspector.model
        written = self.upsert.inspector.model
        if consolidated is not written:
            raise ValueError(
                f"Consolidator is for {consolidated.__name__} "
                f"but Upsert is for {written.__name__}"
            )
        self.screens = tuple(self.screens)
        for screen in self.screens:
            if isinstance(screen, Lookups) and screen.inspector.model is not written:
                raise ValueError(
                    f"Lookups are for {screen.inspector.model.__name__} "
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
        screens: Sequence[Screen] = (),
        lookups: Sequence[Lookup] = (),
        fields: Iterable[str] | None = None,
    ) -> Updater:
        r"""Build an Updater whose parts share one Inspector of ``model``.

        ``fields``, if given, names the model fields the records will fill.
        Each must be one records can fill (see
        :meth:`Inspector.check_fields`), so a misspelled field fails here
        instead of being ignored when the records are consolidated. A lookup's
        ``source`` isn't a model field, so leave it out.

        ``screens`` run first, in order, then ``lookups`` as one
        :class:`~hercpysert.Lookups`, so a screen can supply the values the
        lookups look up. The other arguments after ``model`` are passed on to
        the Consolidator and the Upsert; see :class:`Upsert` for what each
        does.
        """
        inspector = Inspector(model)
        if fields is not None:
            inspector.check_fields(fields)
        return cls(
            Consolidator(inspector, field_settings),
            Upsert(
                inspector,
                field_settings,
                defaults,
                batching=batching,
                check_references=check_references,
            ),
            (*screens, Lookups(inspector, lookups, batching)) if lookups else tuple(screens),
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
        <hercpysert.Batching>`'s arguments, ``"check_references"``,
        ``"fields"``, a list of the fields the records fill, and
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
            "fields",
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
            fields=entry.get("fields"),
        )

    def run(self, session: Session, records: Iterable[Record]) -> UpdateResult:
        r"""Screen ``records``, consolidate them in the order given, and apply them.

        Each step adds to one UpdateResult in turn, so ``rejected`` lists the
        records the screens refused, then those no key could be read from,
        then those the Upsert rejected. Likewise, conflicts within the batch
        come before conflicts with stored rows.
        """
        result = UpdateResult()
        for screen in self.screens:
            records = screen(session, records, result)
        merged, unkeyed, conflicts = self.consolidator.consolidate(records)
        result.rejected.extend((record, "no usable key") for record in unkeyed)
        result.conflicts.extend(conflicts)
        return self.upsert.apply(session, merged, result)
