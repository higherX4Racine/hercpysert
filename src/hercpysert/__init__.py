## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate row-like records and upsert them through SQLAlchemy's ORM."""

from .__about__ import __version__
from .combiners import (
    Add,
    Concatenate,
    Greatest,
    Ignore,
    Least,
    LogicalOr,
    Overwrite,
    Review,
)
from .catalog import COMBINERS, COMPARERS, Catalog
from .comparers import CaseInsensitive, Exact, Rounded, Trimmed, UtcNaive
from .consolidate import Consolidator
from .field_settings import FieldSettings, field_settings_from_dict
from .inspector import Inspector, Reference
from .key_table import Batching
from .lookups import Lookup, Lookups
from .merger import Merger
from .plan import Plan, Step
from .references import ReferenceCheck
from .screens import Screen
from .typedefs import Combiner, Comparer, Conflict, FieldNames, Key, Record
from .update_result import UpdateResult
from .updater import Updater
from .upsert import Upsert

__all__ = [
    "__version__",
    "COMBINERS",
    "COMPARERS",
    "Add",
    "Batching",
    "CaseInsensitive",
    "Catalog",
    "Combiner",
    "Comparer",
    "Concatenate",
    "Conflict",
    "Consolidator",
    "Exact",
    "FieldNames",
    "FieldSettings",
    "Greatest",
    "Ignore",
    "Inspector",
    "Key",
    "Least",
    "Lookup",
    "Lookups",
    "LogicalOr",
    "Merger",
    "Overwrite",
    "Plan",
    "Record",
    "Reference",
    "ReferenceCheck",
    "Review",
    "Rounded",
    "Screen",
    "Step",
    "Trimmed",
    "UpdateResult",
    "Updater",
    "Upsert",
    "UtcNaive",
    "field_settings_from_dict",
]
