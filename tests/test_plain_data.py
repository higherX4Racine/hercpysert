## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.plain_data; no database needed."""

from typing import Any

import pytest

from hercpysert.plain_data import check_entry


@pytest.mark.parametrize("entry", [{}, {"a": 1}, {"a": 1, "b": 2}])
def test_allowed_keys_pass_and_the_entry_comes_back(entry: dict[str, Any]) -> None:
    assert check_entry("thing", entry, "a", "b") is entry


def test_unknown_keys_are_listed_with_the_allowed_ones_sorted() -> None:
    with pytest.raises(
        ValueError, match=r"^unknown thing keys \['c', 'd'\]; expected \['a', 'b'\]$"
    ):
        check_entry("thing", {"d": 1, "a": 1, "c": 1}, "b", "a")


@pytest.mark.parametrize(
    ("entry", "name"), [("ab", "str"), ([("a", 1)], "list"), (None, "NoneType")]
)
def test_a_non_mapping_is_refused(entry: Any, name: str) -> None:
    with pytest.raises(TypeError, match=f"^thing must be a mapping, not {name}$"):
        check_entry("thing", entry, "a")
