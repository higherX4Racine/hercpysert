## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Consolidate row-like records and upsert them through SQLAlchemy's ORM."""

from .__about__ import __version__
from .consolidate import Consolidator, replace
from .inspector import Inspector
from .typedefs import Combiner, FieldNames, Key, Record
from .update_result import UpdateResult
from .updater import Updater
from .upsert import Upsert

__all__ = [
    "__version__",
    "Combiner",
    "Consolidator",
    "FieldNames",
    "Inspector",
    "Key",
    "Record",
    "UpdateResult",
    "Updater",
    "Upsert",
    "replace",
]
