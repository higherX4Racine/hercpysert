## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.consolidate.Consolidator; no database needed."""

from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import DeclarativeBase

from hercpysert import (
    Add,
    CaseInsensitive,
    Concatenate,
    Consolidator,
    FieldSettings,
    Ignore,
    Inspector,
    Key,
    LogicalOr,
    Record,
    Review,
    Rounded,
    Trimmed,
)

from .helpers.db import Coach, Enrollment, Member, Rating, Tag

START = date(2024, 8, 26)
END = date(2025, 6, 6)


def consolidator(
    model: type[DeclarativeBase], settings: dict[str, FieldSettings] | None = None
) -> Consolidator:
    return Consolidator(Inspector(model), settings)


# ---- construction -------------------------------------------------------------


def test_field_settings_cover_every_field() -> None:
    visits = FieldSettings(Add())
    c = consolidator(Member, {"visits": visits})
    assert list(c.field_settings) == ["number", "name", "nickname", "visits", "active"]
    assert c.field_settings["visits"] is visits
    assert c.field_settings["name"] == FieldSettings()


@pytest.mark.parametrize(
    ("settings", "error"),
    [
        ({"visits": Add()}, TypeError),
        ({"nickame": FieldSettings()}, ValueError),
        ({"number": FieldSettings(Add())}, ValueError),
    ],
    ids=["bare-combiner", "typo", "combiner-on-key"],
)
def test_bad_settings_fail_at_construction(settings: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        consolidator(Member, settings)


# ---- key_for ---------------------------------------------------------------------

KEY_CASES: list[tuple[str, type[DeclarativeBase], Record, Key | None]] = [
    # (id, model, row, expected key)
    ("single", Member, {"number": 7}, (7,)),
    ("strips-text", Coach, {"badge": "  A1 "}, ("A1",)),
    ("missing", Member, {"name": "Ann"}, None),
    ("none", Member, {"number": None}, None),
    ("empty-string", Member, {"number": ""}, None),
    ("whitespace", Coach, {"badge": "   "}, None),
    ("zero-is-a-value", Member, {"number": 0}, (0,)),
    ("composite", Rating, {"member_id": 1, "tag_id": 2}, (1, 2)),
    ("composite-missing-part", Rating, {"member_id": 1}, None),
    (
        "nullable-field-blank",
        Enrollment,
        {"member_id": 1, "start": START, "end": ""},
        (1, START, None),
    ),
    ("nullable-field-missing", Enrollment, {"member_id": 1, "start": START}, (1, START, None)),
    (
        "nullable-field-set",
        Enrollment,
        {"member_id": 1, "start": START, "end": END},
        (1, START, END),
    ),
    ("required-part-blank", Enrollment, {"member_id": "", "start": START, "end": END}, None),
    ("primary-key-only", Tag, {"id": 3, "label": "x"}, (3,)),
]


@pytest.mark.parametrize(
    ("model", "row", "expected"),
    [case[1:] for case in KEY_CASES],
    ids=[case[0] for case in KEY_CASES],
)
def test_key_for(model: type[DeclarativeBase], row: Record, expected: Key | None) -> None:
    assert consolidator(model).key_for(row) == expected


def test_compared_key_uses_each_fields_comparer() -> None:
    c = consolidator(Coach, {"badge": FieldSettings(comparer=CaseInsensitive())})
    assert c.compared_key(("AbC",)) == ("abc",)
    assert consolidator(Coach).compared_key(("AbC",)) == ("AbC",)


# ---- consolidate --------------------------------------------------------------------

type ConsolidateCase = tuple[
    str,
    type[DeclarativeBase],
    dict[str, FieldSettings],
    list[Record],
    dict[Key, Record],
    list[Record],
]

CONSOLIDATE_CASES: list[ConsolidateCase] = [
    # (id, model, settings, records, expected merged, expected rejected)
    ("empty", Member, {}, [], {}, []),
    (
        "one-record",
        Member,
        {},
        [{"number": 1, "name": "Ann"}],
        {(1,): {"number": 1, "name": "Ann"}},
        [],
    ),
    (
        "newer-overwrites",
        Member,
        {},
        [{"number": 1, "name": "Ann"}, {"number": 1, "name": "Annie"}],
        {(1,): {"number": 1, "name": "Annie"}},
        [],
    ),
    (
        "blanks-never-overwrite",
        Member,
        {},
        [
            {"number": 1, "name": "Ann", "nickname": "A"},
            {"number": 1, "name": "", "nickname": None},
        ],
        {(1,): {"number": 1, "name": "Ann", "nickname": "A"}},
        [],
    ),
    (
        "blank-first-value-is-skipped",
        Member,
        {},
        [{"number": 1, "name": " "}, {"number": 1, "name": "Ann"}],
        {(1,): {"number": 1, "name": "Ann"}},
        [],
    ),
    (
        "falsy-values-are-not-blank",
        Member,
        {},
        [{"number": 1, "visits": 3, "active": True}, {"number": 1, "visits": 0, "active": False}],
        {(1,): {"number": 1, "visits": 0, "active": False}},
        [],
    ),
    (
        "text-is-stripped",
        Member,
        {},
        [{"number": 1, "name": "  Ann  "}],
        {(1,): {"number": 1, "name": "Ann"}},
        [],
    ),
    (
        "carried-id-kept-discriminator-and-unknown-fields-dropped",
        Coach,
        {},
        [{"badge": "A1", "id": 99, "type": "coach", "shoe_size": 9, "certified": True}],
        {("A1",): {"badge": "A1", "id": 99, "certified": True}},
        [],
    ),
    (
        "combiners",
        Member,
        {
            "visits": FieldSettings(Add()),
            "active": FieldSettings(LogicalOr()),
            "name": FieldSettings(Ignore()),
            "nickname": FieldSettings(Concatenate("/")),
        },
        [
            {"number": 1, "name": "Ann", "nickname": "A", "visits": 2, "active": True},
            {"number": 1, "name": "Annie", "nickname": "Nan", "visits": 3, "active": False},
            {"number": 1, "name": "Anna", "visits": 5},
        ],
        {(1,): {"number": 1, "name": "Ann", "nickname": "A/Nan", "visits": 10, "active": True}},
        [],
    ),
    (
        "keys-kept-apart",
        Member,
        {},
        [{"number": 1, "name": "Ann"}, {"number": 2, "name": "Bo"}],
        {(1,): {"number": 1, "name": "Ann"}, (2,): {"number": 2, "name": "Bo"}},
        [],
    ),
    (
        "exact-keys-differ-by-case",
        Coach,
        {},
        [{"badge": "a1", "family_name": "Ng"}, {"badge": "A1", "family_name": "Ngo"}],
        {
            ("a1",): {"badge": "a1", "family_name": "Ng"},
            ("A1",): {"badge": "A1", "family_name": "Ngo"},
        },
        [],
    ),
    # the first record's spelling of the key is kept
    (
        "case-insensitive-keys-merge",
        Coach,
        {"badge": FieldSettings(comparer=CaseInsensitive())},
        [{"badge": "a1", "family_name": "Ng"}, {"badge": "A1", "family_name": "Ngo"}],
        {("a1",): {"badge": "a1", "family_name": "Ngo"}},
        [],
    ),
    (
        "rounded-composite-key-merges",
        Rating,
        {"tag_id": FieldSettings(comparer=Rounded(0))},
        [{"member_id": 1, "tag_id": 2, "score": 3}, {"member_id": 1, "tag_id": 2.0, "score": 4}],
        {(1, 2): {"member_id": 1, "tag_id": 2, "score": 4}},
        [],
    ),
    # comparers on unconstrained fields don't change how values merge
    (
        "comparer-on-value-field-ignored-here",
        Member,
        {"name": FieldSettings(comparer=Trimmed())},
        [{"number": 1, "name": "Ann"}, {"number": 1, "name": "ANN"}],
        {(1,): {"number": 1, "name": "ANN"}},
        [],
    ),
    (
        "open-and-closed-enrollments",
        Enrollment,
        {"note": FieldSettings(Concatenate("; "))},
        [
            {"member_id": 1, "start": START, "end": "", "note": "joined"},
            {"member_id": 1, "start": START, "end": END, "note": "finished"},
            {"member_id": 1, "start": START, "end": None, "note": "paid"},
        ],
        {
            (1, START, None): {"member_id": 1, "start": START, "end": None, "note": "joined; paid"},
            (1, START, END): {"member_id": 1, "start": START, "end": END, "note": "finished"},
        },
        [],
    ),
    (
        "unusable-keys-rejected-in-order",
        Member,
        {},
        [{"name": "Nobody"}, {"number": 1, "name": "Ann"}, {"number": "  ", "name": "Blank"}],
        {(1,): {"number": 1, "name": "Ann"}},
        [{"name": "Nobody"}, {"number": "  ", "name": "Blank"}],
    ),
]


@pytest.mark.parametrize(
    ("model", "settings", "records", "merged", "rejected"),
    [case[1:] for case in CONSOLIDATE_CASES],
    ids=[case[0] for case in CONSOLIDATE_CASES],
)
def test_consolidate(
    model: type[DeclarativeBase],
    settings: dict[str, FieldSettings],
    records: list[Record],
    merged: dict[Key, Record],
    rejected: list[Record],
) -> None:
    assert consolidator(model, settings).consolidate(records) == (merged, rejected, [])


def test_combiner_gets_old_then_new() -> None:
    calls: list[tuple[Any, Any]] = []

    def spy(old: Any, new: Any) -> Any:
        calls.append((old, new))
        return new

    c = consolidator(Member, {"nickname": FieldSettings(spy)})
    c.consolidate([{"number": 1, "nickname": n} for n in ["a", "", "b", "c"]])
    assert calls == [("a", "b"), ("b", "c")]


def test_output_can_be_fed_back_in() -> None:
    c = consolidator(Member, {"visits": FieldSettings(Add())})
    first, _, _ = c.consolidate([{"number": 1, "visits": 2}])
    again, _, _ = c.consolidate([*first.values(), {"number": 1, "visits": 3}])
    assert again == {(1,): {"number": 1, "visits": 5}}


def test_input_records_are_not_mutated() -> None:
    records = [{"number": 1, "name": " Ann "}, {"number": 1, "name": "Bo"}]
    snapshot = [dict(r) for r in records]
    consolidator(Member).consolidate(records)
    assert records == snapshot


def test_any_iterable_works() -> None:
    def rows() -> Iterator[Record]:
        yield {"number": 1, "name": "Ann"}
        yield {"number": 2, "name": "Bo"}

    merged, _, _ = consolidator(Member).consolidate(rows())
    assert list(merged) == [(1,), (2,)]


# ---- conflicts in Review fields ---------------------------------------------------


def test_review_keeps_the_first_value_and_reports_the_others() -> None:
    c = consolidator(Member, {"name": FieldSettings(Review())})
    merged, rejected, conflicts = c.consolidate(
        [
            {"number": 1, "name": "Ann"},
            {"number": 1, "name": "Ann"},
            {"number": 1, "name": "Annie"},
            {"number": 1, "name": ""},
            {"number": 1, "name": "Anne"},
            {"number": 2, "name": "Bo"},
        ]
    )
    assert merged == {(1,): {"number": 1, "name": "Ann"}, (2,): {"number": 2, "name": "Bo"}}
    assert not rejected
    assert conflicts == [((1,), "name", "Ann", "Annie"), ((1,), "name", "Ann", "Anne")]


def test_review_uses_the_fields_comparer() -> None:
    c = consolidator(Member, {"nickname": FieldSettings(Review(), CaseInsensitive())})
    _, _, conflicts = c.consolidate([{"number": 1, "nickname": n} for n in ["al", "AL", "Bo"]])
    assert conflicts == [((1,), "nickname", "al", "Bo")]


def test_review_conflicts_use_the_merged_records_key() -> None:
    c = consolidator(
        Member,
        {"number": FieldSettings(comparer=Rounded(0)), "name": FieldSettings(Review())},
    )
    merged, _, conflicts = c.consolidate(
        [{"number": 1, "name": "Ann"}, {"number": 1.2, "name": "Bo"}]
    )
    assert list(merged) == [(1,)]
    assert conflicts == [((1,), "name", "Ann", "Bo")]


# ---- carried primary keys -------------------------------------------------------


def test_carried_key_keeps_the_first_value_and_reports_the_others() -> None:
    merged, rejected, conflicts = consolidator(Member).consolidate(
        [
            {"number": 1, "id": 101, "name": "Ann"},
            {"number": 1, "id": "", "name": "Ann"},
            {"number": 1, "id": 102, "name": "Annie"},
            {"number": 2, "name": "Bo"},
            {"number": 2, "id": 202},
        ]
    )
    assert merged == {
        (1,): {"number": 1, "id": 101, "name": "Annie"},
        (2,): {"number": 2, "id": 202, "name": "Bo"},
    }
    assert not rejected
    assert conflicts == [((1,), "id", 101, 102)]
