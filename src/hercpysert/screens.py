## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Steps that check or change records before they are consolidated."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from sqlalchemy.orm import Session

from .typedefs import Record
from .update_result import UpdateResult


class Screen(Protocol):  # pylint: disable=too-few-public-methods  # a protocol of one call
    r"""A step that checks or changes records before they are consolidated.

    An :class:`~hercpysert.Updater` calls its screens in order, each on the
    records the one before it let through, then consolidates what is left.
    A screen returns the records that pass, changed if it fills or fixes
    fields, and adds each record it refuses to ``result.rejected`` with the
    reason. It may also turn one record into several, or into none.

    Any callable with this signature is a screen, a plain function included::

        def no_test_students(session, records, result):
            kept = []
            for record in records:
                if record.get("last_name") == "TEST":
                    result.rejected.append((record, "a test student"))
                else:
                    kept.append(record)
            return kept

    :class:`~hercpysert.Lookups` is a screen.
    """

    def __call__(
        self, session: Session, records: Iterable[Record], result: UpdateResult
    ) -> Iterable[Record]:
        r"""The records that pass; add the others to ``result.rejected``.

        Parameters
        ----------
        session: Session
            The session the batch is written with, for screens that read
            stored rows.
        records: Iterable[Record]
            The records the previous screen let through, in order.
        result: UpdateResult
            The batch's result, whose ``rejected`` list takes each refused
            record as ``(record, reason)``.
        """
