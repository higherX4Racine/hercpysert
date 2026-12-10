## Copyright (C) 2026 by Higher Expectations for Racine County
r"""How each field of a model is compared and combined."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .combiners import Overwrite
from .comparers import Exact
from .inspector import Inspector
from .typedefs import Combiner, Comparer


@dataclass(frozen=True, slots=True)
class FieldSettings:
    r"""The combiner and comparer for one field.

    Parameters
    ----------
    combiner: Combiner
        Merges an older and a newer value of the field. Key fields are never
        combined, so theirs must stay ``Overwrite``.
    comparer: Comparer
        Puts values into the form they are compared in, both when records are
        grouped by key and when stored values are checked for changes.
    """

    combiner: Combiner = Overwrite()
    comparer: Comparer = Exact()


DEFAULT_SETTINGS = FieldSettings()


def resolve_field_settings(
    inspector: Inspector, field_settings: Mapping[str, FieldSettings] | None
) -> dict[str, FieldSettings]:
    r"""Check ``field_settings`` against a model and fill in the defaults.

    Returns
    -------
    dict[str, FieldSettings]
        Settings for every key field and unconstrained field of the model, in
        that order; fields that ``field_settings`` doesn't name get the default.

    Raises
    ------
    TypeError
        If a value isn't a ``FieldSettings``.
    ValueError
        If a name isn't a key or unconstrained field of the model, if a key
        field has a combiner other than ``Overwrite``, or if a comparer doesn't
        accept the Python type of its field's column.
    """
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
            raise ValueError(f"{model}.{name} {_why_not_settable(inspector, name)}")
        if name in inspector.key_fields and not isinstance(settings.combiner, Overwrite):
            raise ValueError(
                f"{model}.{name} is a key field, so it can't have a combiner; "
                "key fields are never combined"
            )
        _check_comparer_type(inspector, name, settings.comparer)

    return {f: given.get(f, DEFAULT_SETTINGS) for f in fields}


def _why_not_settable(inspector: Inspector, name: str) -> str:
    if name == inspector.discriminator:
        return "is the polymorphic discriminator, which is never compared or combined"
    if name in inspector.primary_keys:
        return "is a primary key but not the key, so it is never compared or combined"
    return "is not a field that can have settings"


def _check_comparer_type(inspector: Inspector, name: str, comparer: Comparer) -> None:
    accepts: tuple[type, ...] | None = getattr(comparer, "accepts", None)
    column_type = inspector.python_type(name)
    if accepts is None or column_type is None or issubclass(column_type, accepts):
        return
    raise ValueError(
        f"{type(comparer).__name__} can't compare {inspector.model.__name__}.{name}: "
        f"it accepts {[t.__name__ for t in accepts]}, "
        f"but the column holds {column_type.__name__}"
    )
