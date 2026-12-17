## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.catalog; no database needed."""

from dataclasses import dataclass
from typing import Any

import pytest

from hercpysert import (
    COMBINERS,
    COMPARERS,
    Add,
    CaseInsensitive,
    Catalog,
    Concatenate,
    Exact,
    Greatest,
    Ignore,
    Least,
    LogicalOr,
    Overwrite,
    Review,
    Rounded,
    Trimmed,
    UtcNaive,
)


@dataclass(frozen=True)
class Longest:
    r"""A custom combiner: keep the longer value."""

    def __call__(self, old: str, new: str) -> str:
        return max(old, new, key=len)


def test_builtin_catalogs_hold_every_ready_made_class() -> None:
    combiners = [Add, Concatenate, Greatest, Ignore, Least, LogicalOr, Overwrite, Review]
    comparers = [CaseInsensitive, Exact, Rounded, Trimmed, UtcNaive]
    assert COMBINERS.names == sorted(c.__name__ for c in combiners)
    assert COMPARERS.names == sorted(c.__name__ for c in comparers)


@pytest.mark.parametrize(
    ("catalog", "entry", "expected"),
    [
        (COMBINERS, "Greatest", Greatest()),
        (COMBINERS, {"name": "Greatest"}, Greatest()),
        (COMBINERS, {"name": "Concatenate", "separator": "; "}, Concatenate("; ")),
        (COMPARERS, {"name": "Rounded", "places": 2}, Rounded(2)),
    ],
)
def test_build(catalog: Catalog[Any], entry: Any, expected: Any) -> None:
    assert catalog.build(entry) == expected


def test_build_does_not_mutate_the_entry() -> None:
    entry = {"name": "Rounded", "places": 2}
    COMPARERS.build(entry)
    assert entry == {"name": "Rounded", "places": 2}


@pytest.mark.parametrize(
    ("entry", "error", "match"),
    [
        ("Biggest", ValueError, r"no combiner named 'Biggest'; expected one of \['Add'"),
        ({"separator": ","}, ValueError, "needs a 'name'"),
        (3, TypeError, "must be a name or a mapping with a 'name', not int"),
        ({"name": "Greatest", "places": 2}, TypeError, "places"),
    ],
)
def test_build_refuses(entry: Any, error: type[Exception], match: str) -> None:
    with pytest.raises(error, match=match):
        COMBINERS.build(entry)


def test_register_by_class_name_and_as_a_decorator() -> None:
    catalog = Catalog("combiner", [Overwrite])
    assert catalog.register(Longest) is Longest
    assert "Longest" in catalog
    assert catalog.build("Longest") == Longest()

    @catalog.register
    @dataclass(frozen=True)
    class Shortest:  # pylint: disable=unused-variable
        r"""Registered by decorating it."""

        def __call__(self, old: str, new: str) -> str:
            return min(old, new, key=len)

    assert catalog.names == ["Longest", "Overwrite", "Shortest"]


def test_register_under_another_name() -> None:
    catalog: Catalog[Any] = Catalog("comparer")
    catalog.register(lambda: str.lower, name="lower")
    assert catalog.build("lower")("ABC") == "abc"


def test_names_are_unique() -> None:
    catalog = Catalog("combiner", [Overwrite])
    with pytest.raises(ValueError, match="already a combiner named 'Overwrite'"):
        catalog.register(Ignore, name="Overwrite")


def test_new_catalogs_leave_the_builtin_ones_alone() -> None:
    Catalog("combiner", [Longest])
    assert "Longest" not in COMBINERS
