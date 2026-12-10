## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.combiners."""

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from hercpysert import (
    Add,
    Combiner,
    Concatenate,
    Greatest,
    Ignore,
    Least,
    LogicalOr,
    Overwrite,
    Review,
)

EARLY = date(2023, 8, 28)
LATE = date(2024, 6, 7)

COMBINE_CASES: list[tuple[str, Combiner, Any, Any, Any]] = [
    # (id, combiner, old, new, expected)
    ("overwrite", Overwrite(), "old", "new", "new"),
    ("overwrite-falsy-new", Overwrite(), True, False, False),
    ("ignore", Ignore(), "old", "new", "old"),
    ("ignore-falsy-old", Ignore(), 0, 5, 0),
    ("review", Review(), "old", "new", "old"),
    ("review-falsy-old", Review(), 0, 5, 0),
    ("add-ints", Add(), 2, 3, 5),
    ("add-floats", Add(), 0.5, 0.25, 0.75),
    ("add-decimals", Add(), Decimal("1.10"), Decimal("2.20"), Decimal("3.30")),
    ("add-lists", Add(), [1], [2], [1, 2]),
    ("or-false-false", LogicalOr(), False, False, False),
    ("or-false-true", LogicalOr(), False, True, True),
    ("or-true-false", LogicalOr(), True, False, True),
    ("or-true-true", LogicalOr(), True, True, True),
    ("or-truthy-values", LogicalOr(), 0, "Y", True),
    ("or-falsy-values", LogicalOr(), 0, 0.0, False),
    ("greatest-new", Greatest(), 2, 3, 3),
    ("greatest-old", Greatest(), 3, 2, 3),
    ("greatest-dates", Greatest(), LATE, EARLY, LATE),
    ("greatest-strings", Greatest(), "apple", "banana", "banana"),
    ("least-new", Least(), 3, 2, 2),
    ("least-old", Least(), 2, 3, 2),
    ("least-dates", Least(), LATE, EARLY, EARLY),
    ("least-strings", Least(), "apple", "banana", "apple"),
    ("concatenate", Concatenate(), "ab", "cd", "abcd"),
    ("concatenate-separator", Concatenate("; "), "ab", "cd", "ab; cd"),
    ("concatenate-non-strings", Concatenate("-"), 1, EARLY, "1-2023-08-28"),
]


@pytest.mark.parametrize(
    ("combiner", "old", "new", "expected"),
    [case[1:] for case in COMBINE_CASES],
    ids=[case[0] for case in COMBINE_CASES],
)
def test_combine(combiner: Combiner, old: Any, new: Any, expected: Any) -> None:
    result = combiner(old, new)
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    "combiner",
    [Overwrite(), Ignore(), Review(), Greatest(), Least()],
    ids=["overwrite", "ignore", "review", "greatest", "least"],
)
def test_ties_return_an_equal_value(combiner: Combiner) -> None:
    assert combiner(EARLY, date(2023, 8, 28)) == EARLY


def test_logical_or_folds_into_a_sticky_flag() -> None:
    flag = False
    for value in [False, True, False, False]:
        flag = LogicalOr()(flag, value)
    assert flag is True


@pytest.mark.parametrize(
    ("combiner", "old", "new"),
    [(Add(), 1, "1"), (Greatest(), 1, "1"), (Least(), EARLY, "2024-06-07")],
    ids=["add", "greatest", "least"],
)
def test_mismatched_types_raise(combiner: Combiner, old: Any, new: Any) -> None:
    with pytest.raises(TypeError):
        combiner(old, new)


@pytest.mark.parametrize(
    "cls",
    [Overwrite, Ignore, Review, Add, LogicalOr, Greatest, Least, Concatenate],
)
def test_combiners_are_equal_and_hashable(cls: type[Any]) -> None:
    assert cls() == cls()
    assert hash(cls()) == hash(cls())


def test_concatenate_compares_by_separator() -> None:
    assert Concatenate(", ") == Concatenate(", ")
    assert Concatenate(", ") != Concatenate("; ")
    assert Concatenate().separator == ""


def test_combiners_are_immutable() -> None:
    joiner = Concatenate(", ")
    with pytest.raises(FrozenInstanceError):
        joiner.separator = "; "  # type: ignore[misc]


def test_combiners_use_slots() -> None:
    assert not hasattr(Concatenate(), "__dict__")
