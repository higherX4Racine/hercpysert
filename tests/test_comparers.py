## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.comparers."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from hercpysert import CaseInsensitive, Comparer, Exact, Rounded, Trimmed, UtcNaive

CENTRAL = timezone(timedelta(hours=-6))
NOON_UTC = datetime(2024, 6, 7, 12, 0)

COMPARE_CASES: list[tuple[str, Comparer, Any, Any]] = [
    # (id, comparer, value, expected comparable form)
    ("exact-string", Exact(), "Ann ", "Ann "),
    ("exact-int", Exact(), 7, 7),
    ("case-insensitive", CaseInsensitive(), "AbC", "abc"),
    ("case-insensitive-casefold", CaseInsensitive(), "STRASSE", "strasse"),
    ("case-insensitive-eszett", CaseInsensitive(), "Straße", "strasse"),
    ("trimmed-trailing", Trimmed(), "A1   ", "A1"),
    ("trimmed-keeps-leading", Trimmed(), "  A1", "  A1"),
    ("trimmed-keeps-tabs", Trimmed(), "A1\t", "A1\t"),
    ("rounded-float", Rounded(2), 1.005, Decimal("1.00")),
    ("rounded-float-repr", Rounded(), 0.1, Decimal("0.100000")),
    ("rounded-decimal", Rounded(2), Decimal("1.10"), Decimal("1.10")),
    ("rounded-int", Rounded(1), 3, Decimal("3.0")),
    ("rounded-bool", Rounded(0), True, Decimal("1")),
    ("utc-naive-aware", UtcNaive(), datetime(2024, 6, 7, 6, 0, tzinfo=CENTRAL), NOON_UTC),
    ("utc-naive-utc", UtcNaive(), datetime(2024, 6, 7, 12, 0, tzinfo=UTC), NOON_UTC),
    ("utc-naive-naive", UtcNaive(), NOON_UTC, NOON_UTC),
]


@pytest.mark.parametrize(
    ("comparer", "value", "expected"),
    [case[1:] for case in COMPARE_CASES],
    ids=[case[0] for case in COMPARE_CASES],
)
def test_compare(comparer: Comparer, value: Any, expected: Any) -> None:
    result = comparer(value)
    assert result == expected
    assert type(result) is type(expected)


ALL_COMPARERS = [Exact(), CaseInsensitive(), Trimmed(), Rounded(), UtcNaive()]
ALL_IDS = ["exact", "case-insensitive", "trimmed", "rounded", "utc-naive"]


@pytest.mark.parametrize("comparer", ALL_COMPARERS, ids=ALL_IDS)
def test_none_passes_through(comparer: Comparer) -> None:
    assert comparer(None) is None


SAME_CASES: list[tuple[str, Comparer, Any, Any]] = [
    # (id, comparer, stored value, incoming value) that should count as the same
    ("case", CaseInsensitive(), "ABC", "abc"),
    ("padding", Trimmed(), "A1  ", "A1"),
    ("numeric-vs-float", Rounded(2), Decimal("1.10"), 1.1),
    ("single-precision", Rounded(4), 0.30000001192092896, 0.3),
    ("int-vs-float", Rounded(), 2, 2.0),
    ("time-zones", UtcNaive(), NOON_UTC, datetime(2024, 6, 7, 6, 0, tzinfo=CENTRAL)),
]


@pytest.mark.parametrize(
    ("comparer", "stored", "incoming"),
    [case[1:] for case in SAME_CASES],
    ids=[case[0] for case in SAME_CASES],
)
def test_values_count_as_the_same(comparer: Comparer, stored: Any, incoming: Any) -> None:
    assert comparer(stored) == comparer(incoming)
    assert hash(comparer(stored)) == hash(comparer(incoming))


@pytest.mark.parametrize(
    ("comparer", "stored", "incoming"),
    [
        (Exact(), "ABC", "abc"),
        (CaseInsensitive(), "abc", "abd"),
        (Trimmed(), " A1", "A1"),
        (Rounded(2), 1.11, 1.12),
    ],
    ids=["exact-case", "different-text", "leading-space", "beyond-places"],
)
def test_values_count_as_different(comparer: Comparer, stored: Any, incoming: Any) -> None:
    assert comparer(stored) != comparer(incoming)


ACCEPTS_CASES: list[tuple[str, Comparer, tuple[type, ...]]] = [
    ("exact", Exact(), (object,)),
    ("case-insensitive", CaseInsensitive(), (str,)),
    ("trimmed", Trimmed(), (str,)),
    ("rounded", Rounded(), (int, float, Decimal)),
    ("utc-naive", UtcNaive(), (datetime,)),
]


@pytest.mark.parametrize(
    ("comparer", "accepts"),
    [case[1:] for case in ACCEPTS_CASES],
    ids=[case[0] for case in ACCEPTS_CASES],
)
def test_accepts(comparer: Comparer, accepts: tuple[type, ...]) -> None:
    assert getattr(comparer, "accepts") == accepts


@pytest.mark.parametrize("cls", [Exact, CaseInsensitive, Trimmed, Rounded, UtcNaive])
def test_comparers_are_equal_and_hashable(cls: type[Any]) -> None:
    assert cls() == cls()
    assert hash(cls()) == hash(cls())


def test_rounded_compares_by_places() -> None:
    assert Rounded() == Rounded(6)
    assert Rounded(2) != Rounded(3)


def test_comparers_are_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        Rounded().places = 2  # type: ignore[misc]
