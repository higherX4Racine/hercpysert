## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate incoming records and write them to the database in one step."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from sqlalchemy.orm import DeclarativeBase, Session

from .consolidate import Consolidator
from .field_settings import FieldSettings
from .inspector import Inspector
from .typedefs import Record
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
    ) -> Updater:
        r"""Build an Updater whose two halves share one Inspector of ``model``."""
        inspector = Inspector(model)
        return cls(
            Consolidator(inspector, field_settings),
            Upsert(inspector, field_settings, defaults, chunk_size),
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
