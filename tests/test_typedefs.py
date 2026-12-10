## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.typedefs.

The aliases are only annotations, so these tests pin down what each one
stands for; a change to an alias should be a deliberate change to a test.
"""

from collections.abc import Callable
from typing import Any, TypeAliasType

import pytest

import hercpysert
from hercpysert import typedefs

ALIASES: list[tuple[str, Any]] = [
    # (name, the type it stands for)
    ("Record", dict[str, Any]),
    ("Key", tuple[Any, ...]),
    ("FieldNames", tuple[str, ...]),
    ("Combiner", Callable[[Any, Any], Any]),
    ("Comparer", Callable[[Any], Any]),
    ("Conflict", tuple[typedefs.Key, str, Any, Any]),
    ("NullPattern", tuple[bool, ...]),
]


@pytest.mark.parametrize(("name", "expected"), ALIASES, ids=[n for n, _ in ALIASES])
def test_alias_values(name: str, expected: Any) -> None:
    alias = getattr(typedefs, name)
    assert isinstance(alias, TypeAliasType)
    assert alias.__name__ == name
    assert alias.__value__ == expected


PUBLIC = ["Record", "Key", "FieldNames", "Combiner", "Comparer", "Conflict"]


@pytest.mark.parametrize("name", PUBLIC)
def test_public_aliases_are_exported(name: str) -> None:
    assert name in hercpysert.__all__
    assert getattr(hercpysert, name) is getattr(typedefs, name)


def test_null_pattern_is_internal() -> None:
    assert "NullPattern" not in hercpysert.__all__
