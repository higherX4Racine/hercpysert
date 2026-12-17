## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate incoming records and write them to the database in one step."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import DeclarativeBase, Session

from .catalog import COMBINERS, COMPARERS, Catalog
from .consolidate import Consolidator
from .field_settings import FieldSettings, field_settings_from_dict
from .inspector import Inspector
from .plain_data import check_entry
from .typedefs import Combiner, Comparer, Record
from .update_result import UpdateResult
from .upsert import Upsert


@dataclass
class Updater:
    r"""Run a Consolidator over incoming records, then apply an Upsert.

    The caller decides the order of the records (oldest first) and owns the
    transaction: ``run`` neither sorts nor commits.

    Parameters
    ----------
    consolidator: Consolidator
        Folds the incoming records into one record per key.
    upsert: Upsert
        Writes the consolidated records to the database.
    """

    consolidator: Consolidator
    upsert: Upsert

    def __post_init__(self) -> None:
        consolidated = self.consolidator.inspector.model
        written = self.upsert.inspector.model
        if consolidated is not written:
            raise ValueError(
                f"Consolidator is for {consolidated.__name__} "
                f"but Upsert is for {written.__name__}"
            )
        if self.consolidator.field_settings != self.upsert.field_settings:
            raise ValueError(
                f"Consolidator and Upsert for {consolidated.__name__} "
                "have different field settings"
            )

    @classmethod
    def for_model(
        cls,
        model: type[DeclarativeBase],
        field_settings: Mapping[str, FieldSettings] | None = None,
        defaults: Record | None = None,
        chunk_size: int = 1000,
        check_references: bool = True,
    ) -> Updater:
        r"""Build an Updater whose two halves share one Inspector of ``model``.

        The arguments after ``model`` are passed on to the Consolidator and
        the Upsert; see :class:`Upsert` for what each does.
        """
        inspector = Inspector(model)
        return cls(
            Consolidator(inspector, field_settings),
            Upsert(inspector, field_settings, defaults, chunk_size, check_references),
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
        ``"defaults"`` record, a ``"chunk_size"`` and ``"check_references"``::

            Updater.from_dict(Enrollment, {
                "field_settings": {"end_date": {"combiner": "Greatest"}},
                "defaults": {"sped": False},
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
            "chunk_size",
            "check_references",
        )
        settings = field_settings_from_dict(entry.get("field_settings", {}), combiners, comparers)
        return cls.for_model(
            model,
            settings or None,
            entry.get("defaults"),
            entry.get("chunk_size", 1000),
            entry.get("check_references", True),
        )

    def run(self, session: Session, records: Iterable[Record]) -> UpdateResult:
        r"""Consolidate ``records`` in the order given and apply them.

        Records that no key could be read from are listed first in
        ``rejected``, followed by any the Upsert rejected. Likewise, conflicts
        within the batch come before conflicts with stored rows.
        """
        merged, unkeyed, conflicts = self.consolidator.consolidate(records)
        result = self.upsert.apply(session, merged)
        result.rejected[:0] = [(record, "no usable key") for record in unkeyed]
        result.conflicts[:0] = conflicts
        return result
