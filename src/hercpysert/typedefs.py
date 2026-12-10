## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Type aliases shared across the package."""

from collections.abc import Callable
from typing import Any

type Record = dict[str, Any]
r"""One row's values, keyed by the ORM attribute names of a model."""
type Key = tuple[Any, ...]
r"""The values of a model's key fields, in ``Inspector.key_fields`` order."""
type FieldNames = tuple[str, ...]
r"""An ordered collection of ORM attribute names."""
type Combiner = Callable[[Any, Any], Any]
r"""Merges an older and a newer value of one field: ``(old, new) -> combined``."""
type Comparer = Callable[[Any], Any]
r"""Puts a value into the form it is compared in: ``value -> comparable``."""
type Conflict = tuple[Key, str, Any, Any]
r"""A disagreement a Review field reported: ``(key, field, kept, reported)``."""
type NullPattern = tuple[bool, ...]
r"""Which of a key's fields are NULL."""
