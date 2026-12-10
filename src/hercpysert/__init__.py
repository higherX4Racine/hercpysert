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
)
from .consolidate import Consolidator
from .inspector import Inspector
from .typedefs import Combiner, FieldNames, Key, Record
from .update_result import UpdateResult
from .updater import Updater
from .upsert import Upsert

__all__ = [
    "__version__",
    "Add",
    "Combiner",
    "Concatenate",
    "Consolidator",
    "FieldNames",
    "Greatest",
    "Ignore",
    "Inspector",
    "Key",
    "Least",
    "LogicalOr",
    "Overwrite",
    "Record",
    "UpdateResult",
    "Updater",
    "Upsert",
]
