## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.text."""

from datetime import date
from typing import Any

import pytest

from hercpysert.text import clean, is_blank

CLEAN_CASES: list[tuple[str, Any, Any]] = [
    # (id, value, expected)
    ("plain", "Ann", "Ann"),
    ("padded", "  Ann  ", "Ann"),
    ("tabs-and-newlines", "\tAnn\r\n", "Ann"),
    ("inner-space-kept", " Ann  Smith ", "Ann  Smith"),
    ("only-spaces", "   ", ""),
    ("empty", "", ""),
    ("none", None, None),
    ("int", 0, 0),
    ("float", 1.5, 1.5),
    ("false", False, False),
    ("date", date(2024, 6, 7), date(2024, 6, 7)),
]


@pytest.mark.parametrize(
    ("value", "expected"),
    [case[1:] for case in CLEAN_CASES],
    ids=[case[0] for case in CLEAN_CASES],
)
def test_clean(value: Any, expected: Any) -> None:
    result = clean(value)
    assert result == expected
    assert type(result) is type(expected)


def test_clean_returns_non_strings_unchanged() -> None:
    value = [" a "]
    assert clean(value) is value


BLANK_CASES: list[tuple[str, Any, bool]] = [
    # (id, value, expected)
    ("none", None, True),
    ("empty", "", True),
    ("spaces", "  ", False),  # clean() first if whitespace should count as blank
    ("text", "x", False),
    ("zero", 0, False),
    ("zero-float", 0.0, False),
    ("false", False, False),
    ("empty-list", [], False),
    ("date", date(2024, 6, 7), False),
]


@pytest.mark.parametrize(
    ("value", "expected"),
    [case[1:] for case in BLANK_CASES],
    ids=[case[0] for case in BLANK_CASES],
)
def test_is_blank(value: Any, expected: bool) -> None:
    assert is_blank(value) is expected


@pytest.mark.parametrize("value", ["", " ", " \t\n"], ids=["empty", "space", "mixed"])
def test_whitespace_is_blank_after_clean(value: str) -> None:
    assert is_blank(clean(value))
