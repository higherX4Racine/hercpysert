## Copyright (C) 2026 by Higher Expectations for Racine County
r"""The field-by-field merge rules shared by Consolidator and Upsert."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .combiners import Overwrite, Review
from .field_settings import DEFAULT_SETTINGS, FieldSettings
from .inspector import Inspector
from .text import is_blank
from .typedefs import Comparer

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
        self.field_settings = self._bind(field_settings)
        self._rules = {
            **dict.fromkeys(inspector.carried_keys, CARRIED_KEY_SETTINGS),
            **self.field_settings,
        }

    def _bind(
        self, field_settings: Mapping[str, FieldSettings] | None
    ) -> dict[str, FieldSettings]:
        r"""Check ``field_settings`` against the model and fill in the defaults.

        Returns
        -------
        dict[str, FieldSettings]
            Settings for every key field and unconstrained field of the model,
            in that order; fields that ``field_settings`` doesn't name get the
            default.

        Raises
        ------
        TypeError
            If a value isn't a ``FieldSettings``.
        ValueError
            If a name isn't a key or unconstrained field of the model, if a key
            field has a combiner other than ``Overwrite``, or if a comparer
            doesn't accept the Python type of its field's column.
        """
        inspector = self.inspector
        given = dict(field_settings or {})
        model = inspector.model.__name__
        fields = (*inspector.key_fields, *inspector.unconstrained_fields)

        for name, settings in given.items():
            if not isinstance(settings, FieldSettings):
                raise TypeError(
                    f"settings for {model}.{name} must be a FieldSettings, "
                    f"not {type(settings).__name__}"
                )
            if name not in fields:
                raise ValueError(f"{model}.{name} {self._why_not_settable(name)}")
            if name in inspector.key_fields and not isinstance(settings.combiner, Overwrite):
                raise ValueError(
                    f"{model}.{name} is a key field, so it can't have a combiner; "
                    "key fields are never combined"
                )
            self._check_comparer_type(name, settings.comparer)

        return {f: given.get(f, DEFAULT_SETTINGS) for f in fields}

    def _why_not_settable(self, name: str) -> str:
        r"""Why ``name`` can't have settings, to finish an error message."""
        if name == self.inspector.discriminator:
            return "is the polymorphic discriminator, which is never compared or combined"
        if name in self.inspector.primary_keys:
            return "is a primary key but not the key, so it is never compared or combined"
        return "is not a field that can have settings"

    def _check_comparer_type(self, name: str, comparer: Comparer) -> None:
        r"""Raise ``ValueError`` if ``comparer`` doesn't accept ``name``'s column type."""
        accepts: tuple[type, ...] | None = getattr(comparer, "accepts", None)
        column_type = self.inspector.python_type(name)
        if accepts is None or column_type is None or issubclass(column_type, accepts):
            return
        raise ValueError(
            f"{type(comparer).__name__} can't compare {self.inspector.model.__name__}.{name}: "
            f"it accepts {[t.__name__ for t in accepts]}, "
            f"but the column holds {column_type.__name__}"
        )

    def merge(self, field: str, older: Any, newer: Any) -> Any:
        r"""Merge two values of ``field``, ``older`` first.

        A blank value (``None`` or ``""``) carries no information, so the
        other value is kept. Values aren't stripped here: the Consolidator
        strips incoming strings before they are merged. Two non-blank values
        are merged with the field's combiner.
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
