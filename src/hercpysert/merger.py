## Copyright (C) 2026 by Higher Expectations for Racine County
r"""The field-by-field merge rules shared by Consolidator and Upsert."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .combiners import Review
from .field_settings import FieldSettings, resolve_field_settings
from .inspector import Inspector
from .text import is_blank

CARRIED_KEY_SETTINGS = FieldSettings(combiner=Review())
r"""How carried primary keys merge: the first value is kept and others reported."""


class Merger:
    r"""Merge and compare values of a model's fields by their settings.

    Consolidator and Upsert both inherit from Merger, so a conflict between
    two incoming records is settled the same way as a conflict between an
    incoming record and a stored row: the stored row is treated as the oldest
    record of all.

    A carried primary key (see :attr:`Inspector.carried_keys`) follows fixed
    settings, :data:`CARRIED_KEY_SETTINGS`: its first value is kept, and a
    differing later value is reported as a conflict, the way ``Review``
    reports one. A stored row's primary key therefore never changes.

    Parameters
    ----------
    inspector: Inspector
        Describes the model whose values are merged.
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
        self._rules = {
            **dict.fromkeys(inspector.carried_keys, CARRIED_KEY_SETTINGS),
            **self.field_settings,
        }

    def merge(self, field: str, older: Any, newer: Any) -> Any:
        r"""Merge two values of ``field``, ``older`` first.

        A blank value (``None`` or ``""``) carries no information, so the
        other value is kept. Two non-blank values are merged with the field's
        combiner.
        """
        if is_blank(newer):
            return older
        if is_blank(older):
            return newer
        return self._rules[field].combiner(older, newer)

    def conflicts(self, field: str, older: Any, newer: Any) -> bool:
        r"""Whether merging ``newer`` into ``older`` is a conflict to report.

        It is when ``field``'s combiner is :class:`~hercpysert.Review`, or
        ``field`` is a carried primary key, and both values are non-blank and
        differ under the field's comparer.
        """
        if not isinstance(self._rules[field].combiner, Review):
            return False
        if is_blank(older) or is_blank(newer):
            return False
        return self.compare(field, older) != self.compare(field, newer)

    def compare(self, field: str, value: Any) -> Any:
        r"""``value`` in the form that ``field``'s comparer gives it.

        Two values of a field are the same when their compared forms are equal.
        """
        return self._rules[field].comparer(value)
