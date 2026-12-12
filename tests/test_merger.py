## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.merger.Merger; no database needed."""

from typing import Any

import pytest

from hercpysert import (
    Add,
    CaseInsensitive,
    Concatenate,
    Consolidator,
    FieldSettings,
    Ignore,
    Inspector,
    Merger,
    Review,
    Upsert,
)

from .helpers.db import Member


def merger(**field_settings: FieldSettings) -> Merger:
    return Merger(Inspector(Member), field_settings)


def test_field_settings_cover_every_field() -> None:
    visits = FieldSettings(Add())
    m = merger(visits=visits)
    assert list(m.field_settings) == ["number", "name", "nickname", "visits", "active"]
    assert m.field_settings["visits"] is visits
    assert m.field_settings["name"] == FieldSettings()


def test_bad_settings_fail_at_construction() -> None:
    with pytest.raises(ValueError, match="key field"):
        merger(number=FieldSettings(Add()))


@pytest.mark.parametrize("subclass", [Consolidator, Upsert])
def test_consolidator_and_upsert_are_mergers(subclass: type[Merger]) -> None:
    assert issubclass(subclass, Merger)


MERGE_CASES: list[tuple[str, dict[str, FieldSettings], str, Any, Any, Any]] = [
    # (id, field settings, field, older, newer, merged)
    ("default-overwrites", {}, "name", "Ann", "Annie", "Annie"),
    ("combiner-gets-older-then-newer", {"nickname": FieldSettings(Concatenate("|"))},
     "nickname", "A", "B", "A|B"),
    ("ignore-keeps-older", {"name": FieldSettings(Ignore())}, "name", "Ann", "Annie", "Ann"),
    ("add-adds", {"visits": FieldSettings(Add())}, "visits", 2, 3, 5),
    ("blank-newer-keeps-older", {}, "name", "Ann", "", "Ann"),
    ("none-newer-keeps-older", {}, "name", "Ann", None, "Ann"),
    ("blank-older-takes-newer", {"name": FieldSettings(Ignore())}, "name", "", "Ann", "Ann"),
    ("none-older-takes-newer", {"visits": FieldSettings(Add())}, "visits", None, 3, 3),
    ("both-blank-keeps-older", {}, "nickname", None, "", None),
    ("zero-is-not-blank", {"visits": FieldSettings(Add())}, "visits", 0, 3, 3),
    ("false-is-not-blank", {}, "active", True, False, False),
]


@pytest.mark.parametrize(
    ("settings", "field", "older", "newer", "merged"),
    [case[1:] for case in MERGE_CASES],
    ids=[case[0] for case in MERGE_CASES],
)
def test_merge(
    settings: dict[str, FieldSettings], field: str, older: Any, newer: Any, merged: Any
) -> None:
    assert merger(**settings).merge(field, older, newer) == merged


def test_merge_doesnt_call_combiner_for_blanks() -> None:
    calls: list[tuple[Any, Any]] = []

    def record_call(old: Any, new: Any) -> Any:
        calls.append((old, new))
        return new

    m = merger(name=FieldSettings(record_call))
    m.merge("name", None, "Ann")
    m.merge("name", "Ann", "")
    assert not calls
    m.merge("name", "Ann", "Annie")
    assert calls == [("Ann", "Annie")]


def test_compare_uses_the_fields_comparer() -> None:
    m = merger(nickname=FieldSettings(comparer=CaseInsensitive()))
    assert m.compare("nickname", "Ann") == m.compare("nickname", "ANN")
    assert m.compare("name", "Ann") != m.compare("name", "ANN")
    assert m.compare("nickname", None) is None


CONFLICT_CASES: list[tuple[str, dict[str, FieldSettings], Any, Any, bool]] = [
    # (id, settings for "nickname", older, newer, conflicts)
    ("review-differs", {"nickname": FieldSettings(Review())}, "A", "B", True),
    ("review-same", {"nickname": FieldSettings(Review())}, "A", "A", False),
    ("review-blank-older", {"nickname": FieldSettings(Review())}, None, "B", False),
    ("review-blank-newer", {"nickname": FieldSettings(Review())}, "A", "", False),
    ("review-comparer-agrees",
     {"nickname": FieldSettings(Review(), CaseInsensitive())}, "a", "A", False),
    ("review-comparer-differs",
     {"nickname": FieldSettings(Review(), CaseInsensitive())}, "a", "B", True),
    ("ignore-never-conflicts", {"nickname": FieldSettings(Ignore())}, "A", "B", False),
    ("overwrite-never-conflicts", {}, "A", "B", False),
]


@pytest.mark.parametrize(
    ("settings", "older", "newer", "expected"),
    [case[1:] for case in CONFLICT_CASES],
    ids=[case[0] for case in CONFLICT_CASES],
)
def test_conflicts(
    settings: dict[str, FieldSettings], older: Any, newer: Any, expected: bool
) -> None:
    assert merger(**settings).conflicts("nickname", older, newer) is expected


def test_review_merges_like_ignore() -> None:
    m = merger(nickname=FieldSettings(Review()))
    assert m.merge("nickname", "A", "B") == "A"
    assert m.merge("nickname", None, "B") == "B"


# ---- carried primary keys -----------------------------------------------------------


def test_carried_key_keeps_its_first_value() -> None:
    assert merger().merge("id", 101, 102) == 101


def test_carried_key_takes_a_value_when_it_has_none() -> None:
    assert merger().merge("id", None, 102) == 102


def test_carried_key_reports_only_a_differing_value() -> None:
    m = merger()
    assert m.conflicts("id", 101, 102)
    assert not m.conflicts("id", 101, 101)
    assert not m.conflicts("id", None, 102)


def test_carried_key_is_not_among_the_field_settings() -> None:
    assert "id" not in merger().field_settings
