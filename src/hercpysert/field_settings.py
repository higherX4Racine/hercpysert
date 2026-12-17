## Copyright (C) 2026 by Higher Expectations for Racine County
r"""How each field of a model is compared and combined."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .catalog import COMBINERS, COMPARERS, Catalog
from .combiners import Overwrite
from .comparers import Exact
from .plain_data import check_entry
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

    @classmethod
    def from_dict(
        cls,
        entry: Mapping[str, Any],
        combiners: Catalog[Combiner] = COMBINERS,
        comparers: Catalog[Comparer] = COMPARERS,
    ) -> FieldSettings:
        r"""Make settings from plain data, such as a field's entry in a JSON file.

        ``entry`` may have a ``"combiner"`` and a ``"comparer"``, each a name
        or a mapping with a ``"name"`` and keyword arguments (see
        :class:`~hercpysert.catalog.Catalog`); a part it leaves out keeps its
        default::

            FieldSettings.from_dict({"combiner": "Greatest"})
            FieldSettings.from_dict({"comparer": {"name": "Rounded", "places": 2}})

        Parameters
        ----------
        entry: Mapping[str, Any]
            The field's settings as plain data.
        combiners: Catalog[Combiner]
            Where combiner names are looked up.
        comparers: Catalog[Comparer]
            Where comparer names are looked up.

        Raises
        ------
        TypeError
            If ``entry`` isn't a mapping, or a part's arguments don't fit.
        ValueError
            If ``entry`` has keys other than ``"combiner"`` and
            ``"comparer"``, or a part names nothing in its catalog. The
            error's notes say which part.
        """
        entry = check_entry("field settings", entry, "combiner", "comparer")
        parts: dict[str, Any] = {}
        for part, catalog in (("combiner", combiners), ("comparer", comparers)):
            if part not in entry:
                continue
            try:
                parts[part] = catalog.build(entry[part])
            except (TypeError, ValueError) as err:
                err.add_note(f"in {part}")
                raise
        return cls(**parts)


DEFAULT_SETTINGS = FieldSettings()


def field_settings_from_dict(
    entries: Mapping[str, Mapping[str, Any]],
    combiners: Catalog[Combiner] = COMBINERS,
    comparers: Catalog[Comparer] = COMPARERS,
) -> dict[str, FieldSettings]:
    r"""Make each field's settings from plain data, with :meth:`FieldSettings.from_dict`.

    ``entries`` maps field names to their settings, such as
    ``{"end_date": {"combiner": "Greatest"}}``. Field names aren't checked
    here: that happens when the settings meet a model, in the Consolidator
    and Upsert. A mistake's notes name the field.
    """
    settings: dict[str, FieldSettings] = {}
    for name, entry in entries.items():
        try:
            settings[name] = FieldSettings.from_dict(entry, combiners, comparers)
        except (TypeError, ValueError) as err:
            err.add_note(f"in field_settings.{name}")
            raise
    return settings
