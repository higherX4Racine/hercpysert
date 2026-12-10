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
from .comparers import CaseInsensitive, Exact, Rounded, Trimmed, UtcNaive
from .consolidate import Consolidator
from .field_settings import FieldSettings
from .inspector import Inspector
from .merger import Merger
from .typedefs import Combiner, Comparer, Conflict, FieldNames, Key, Record
from .update_result import UpdateResult
from .updater import Updater
from .upsert import Upsert

__all__ = [
    "__version__",
    "Add",
    "CaseInsensitive",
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
    "LogicalOr",
    "Merger",
    "Overwrite",
    "Record",
    "Review",
    "Rounded",
    "Trimmed",
    "UpdateResult",
    "Updater",
    "Upsert",
    "UtcNaive",
]
