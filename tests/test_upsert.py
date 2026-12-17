## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.upsert.Upsert.

Upsert's input is normally a Consolidator's output. These tests build it with
``keyed`` so that they depend on Upsert alone, and store the "before" rows
with plain ORM inserts.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.orm import DeclarativeBase, Session

from hercpysert import (
    Add,
    Batching,
    CaseInsensitive,
    Concatenate,
    FieldSettings,
    Greatest,
    Ignore,
    Inspector,
    Key,
    LogicalOr,
    Record,
    Review,
    Rounded,
    Trimmed,
    UpdateResult,
    Upsert,
)
from hercpysert.upsert import (
    AMBIGUOUS_KEY,
    SHARED_PRIMARY_KEY,
    SHARED_ROW,
    TAKEN_PRIMARY_KEY,
)

from .helpers.db import (
    Coach,
    Enrollment,
    Label,
    Member,
    Person,
    Rating,
    StatementLog,
    Tag,
    add_member,
    assert_stored,
    count_rows,
    keyed,
)

START = date(2024, 8, 26)
LATER = date(2025, 8, 25)
END = date(2025, 6, 6)

ANN: Record = {"number": 1, "name": "Ann", "nickname": "A", "visits": 2, "active": True}


def apply(
    session: Session, model: type[DeclarativeBase], records: list[Record], **settings: Any
) -> UpdateResult:
    r"""Run a new Upsert for ``model`` over ``records``."""
    return Upsert(Inspector(model), **settings).apply(session, keyed(model, records))


def requires_sqlite(session: Session) -> None:
    r"""Skip tests that rely on SQLite's collations or type affinity."""
    if session.get_bind().dialect.name != "sqlite":
        pytest.skip("relies on SQLite's comparison rules")


# ---- construction -------------------------------------------------------------


def test_settings_are_kept() -> None:
    defaults = {"visits": 0}
    batching = Batching(max_parameters=7)
    upsert = Upsert(
        Inspector(Member),
        {"visits": FieldSettings(comparer=Rounded())},
        defaults,
        batching=batching,
    )
    defaults["visits"] = 5
    assert upsert.defaults == {"visits": 0}  # a copy, not the caller's dict
    assert upsert.batching is batching
    assert upsert.field_settings["visits"] == FieldSettings(comparer=Rounded())
    assert upsert.field_settings["name"] == FieldSettings()


@pytest.mark.parametrize(
    "defaults",
    [{"badge": "A1"}, {"id": 1}, {"type": "coach"}, {"certifed": False}],
    ids=["key-field", "primary-key", "discriminator", "typo"],
)
def test_defaults_must_be_updatable_fields(defaults: Record) -> None:
    with pytest.raises(ValueError, match="can't update"):
        Upsert(Inspector(Coach), defaults=defaults)


@pytest.mark.parametrize(
    ("settings", "error"),
    [({"name": Trimmed()}, TypeError), ({"nme": FieldSettings()}, ValueError)],
    ids=["bare-comparer", "typo"],
)
def test_bad_settings_fail_at_construction(settings: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        Upsert(Inspector(Member), settings)


# ---- applying -------------------------------------------------------------------

type ApplyCase = tuple[
    str,
    type[DeclarativeBase],
    dict[str, Any],
    list[Record],
    list[Record],
    UpdateResult,
    dict[Key, Record],
]

APPLY_CASES: list[ApplyCase] = [
    # (id, model, Upsert settings, rows stored first, records,
    #  expected result, expected stored rows afterwards)
    ("empty", Member, {}, [], [], UpdateResult(), {}),
    (
        "insert-uses-column-defaults",
        Member,
        {},
        [],
        [{"number": 1, "name": "Ann"}],
        UpdateResult(added=[(1,)]),
        {(1,): {"name": "Ann", "nickname": None, "visits": 0, "active": True}},
    ),
    (
        "insert-uses-upsert-defaults",
        Member,
        {"defaults": {"nickname": "?", "visits": 1}},
        [],
        [{"number": 1, "name": "Ann", "visits": 4}],
        UpdateResult(added=[(1,)]),
        {(1,): {"nickname": "?", "visits": 4}},
    ),
    (
        "new-row-missing-required",
        Coach,
        {},
        [],
        [{"badge": "A1", "given_name": "Bo"}],
        UpdateResult(rejected=[(("A1",), "new row missing ['family_name', 'certified']")]),
        {},
    ),
    (
        "default-fills-required",
        Coach,
        {"defaults": {"certified": False}},
        [],
        [{"badge": "A1", "family_name": "Ng"}],
        UpdateResult(added=[("A1",)]),
        {("A1",): {"family_name": "Ng", "certified": False}},
    ),
    (
        "update-changed-field",
        Member,
        {},
        [ANN],
        [{"number": 1, "name": "Annie", "visits": 2}],
        UpdateResult(changes=[((1,), "name", "Ann", "Annie")]),
        {(1,): {"name": "Annie", "nickname": "A", "visits": 2}},
    ),
    (
        "same-values-no-change",
        Member,
        {},
        [ANN],
        [dict(ANN)],
        UpdateResult(),
        {(1,): {"name": "Ann"}},
    ),
    (
        "defaults-leave-existing-rows-alone",
        Member,
        {"defaults": {"nickname": "?", "visits": 0}},
        [ANN],
        [{"number": 1, "name": "Ann"}],
        UpdateResult(),
        {(1,): {"nickname": "A", "visits": 2}},
    ),
    (
        "update-needs-no-required-fields",
        Coach,
        {},
        [{"badge": "A1", "family_name": "Ng", "certified": False}],
        [{"badge": "A1", "certified": True}],
        UpdateResult(changes=[(("A1",), "certified", False, True)]),
        {("A1",): {"family_name": "Ng", "certified": True}},
    ),
    (
        "insert-update-and-reject-together",
        Member,
        {},
        [ANN],
        [{"number": 1, "visits": 3}, {"number": 2, "name": "Bo"}, {"number": 3, "nickname": "C"}],
        UpdateResult(
            added=[(2,)],
            changes=[((1,), "visits", 2, 3)],
            rejected=[((3,), "new row missing ['name']")],
        ),
        {(1,): {"visits": 3}, (2,): {"name": "Bo"}},
    ),
    (
        "primary-key-only-model",
        Tag,
        {},
        [{"id": 1, "label": "old"}],
        [{"id": 1, "label": "new"}, {"id": 2, "label": "two"}],
        UpdateResult(added=[(2,)], changes=[((1,), "label", "old", "new")]),
        {(1,): {"label": "new"}, (2,): {"label": "two"}},
    ),
    # comparers decide whether a stored value changed
    (
        "comparer-hides-case-change",
        Member,
        {"field_settings": {"nickname": FieldSettings(comparer=CaseInsensitive())}},
        [ANN],
        [{"number": 1, "nickname": "a", "name": "ANN"}],
        UpdateResult(changes=[((1,), "name", "Ann", "ANN")]),
        {(1,): {"nickname": "A", "name": "ANN"}},
    ),
    (
        "comparer-hides-number-type",
        Member,
        {"field_settings": {"visits": FieldSettings(comparer=Rounded())}},
        [ANN],
        [{"number": 1, "visits": 2.0000001}],
        UpdateResult(),
        {(1,): {"visits": 2}},
    ),
    (
        "exact-sees-case-change",
        Member,
        {},
        [ANN],
        [{"number": 1, "nickname": "a"}],
        UpdateResult(changes=[((1,), "nickname", "A", "a")]),
        {(1,): {"nickname": "a"}},
    ),
    # incoming values are merged into stored ones, the stored value first
    (
        "logical-or-keeps-stored-true",
        Member,
        {"field_settings": {"active": FieldSettings(LogicalOr())}},
        [ANN],
        [{"number": 1, "active": False}],
        UpdateResult(),
        {(1,): {"active": True}},
    ),
    (
        "add-adds-to-stored",
        Member,
        {"field_settings": {"visits": FieldSettings(Add())}},
        [ANN],
        [{"number": 1, "visits": 3}],
        UpdateResult(changes=[((1,), "visits", 2, 5)]),
        {(1,): {"visits": 5}},
    ),
    (
        "greatest-keeps-larger-stored",
        Member,
        {"field_settings": {"visits": FieldSettings(Greatest())}},
        [ANN],
        [{"number": 1, "visits": 1}, {"number": 2, "name": "Bo", "visits": 4}],
        UpdateResult(added=[(2,)]),
        {(1,): {"visits": 2}, (2,): {"visits": 4}},
    ),
    (
        "ignore-keeps-stored",
        Member,
        {"field_settings": {"name": FieldSettings(Ignore())}},
        [ANN],
        [{"number": 1, "name": "Annie"}],
        UpdateResult(),
        {(1,): {"name": "Ann"}},
    ),
    (
        "ignore-fills-stored-null",
        Member,
        {"field_settings": {"nickname": FieldSettings(Ignore())}},
        [{**ANN, "nickname": None}],
        [{"number": 1, "nickname": "A"}],
        UpdateResult(changes=[((1,), "nickname", None, "A")]),
        {(1,): {"nickname": "A"}},
    ),
    (
        "concatenate-appends-to-stored",
        Member,
        {"field_settings": {"nickname": FieldSettings(Concatenate("; "))}},
        [ANN],
        [{"number": 1, "nickname": "B"}],
        UpdateResult(changes=[((1,), "nickname", "A", "A; B")]),
        {(1,): {"nickname": "A; B"}},
    ),
    (
        "blank-incoming-keeps-stored",
        Member,
        {},
        [ANN],
        [{"number": 1, "nickname": None, "name": ""}],
        UpdateResult(),
        {(1,): {"nickname": "A", "name": "Ann"}},
    ),
    # Review keeps the stored value and reports a differing incoming one
    (
        "review-reports-and-keeps-stored",
        Member,
        {"field_settings": {"name": FieldSettings(Review())}},
        [ANN],
        [{"number": 1, "name": "Annie", "visits": 3}],
        UpdateResult(
            changes=[((1,), "visits", 2, 3)], conflicts=[((1,), "name", "Ann", "Annie")]
        ),
        {(1,): {"name": "Ann", "visits": 3}},
    ),
    (
        "review-agreement-is-not-a-conflict",
        Member,
        {"field_settings": {"nickname": FieldSettings(Review(), CaseInsensitive())}},
        [ANN],
        [{"number": 1, "nickname": "a"}],
        UpdateResult(),
        {(1,): {"nickname": "A"}},
    ),
    (
        "review-fills-stored-null",
        Member,
        {"field_settings": {"nickname": FieldSettings(Review())}},
        [{**ANN, "nickname": None}],
        [{"number": 1, "nickname": "B"}],
        UpdateResult(changes=[((1,), "nickname", None, "B")]),
        {(1,): {"nickname": "B"}},
    ),
    (
        "review-new-row-has-no-conflict",
        Member,
        {"field_settings": {"name": FieldSettings(Review())}},
        [],
        [{"number": 2, "name": "Bo"}],
        UpdateResult(added=[(2,)]),
        {(2,): {"name": "Bo"}},
    ),
    (
        "comparer-sees-merged-value",
        Member,
        {"field_settings": {"nickname": FieldSettings(Concatenate(), CaseInsensitive())}},
        [{**ANN, "nickname": "Ab"}],
        [{"number": 1, "nickname": ""}],
        UpdateResult(),
        {(1,): {"nickname": "Ab"}},
    ),
]


@pytest.mark.parametrize(
    ("model", "settings", "before", "records", "result", "after"),
    [case[1:] for case in APPLY_CASES],
    ids=[case[0] for case in APPLY_CASES],
)
def test_apply(
    db_session: Session,
    model: type[DeclarativeBase],
    settings: dict[str, Any],
    before: list[Record],
    records: list[Record],
    result: UpdateResult,
    after: dict[Key, Record],
) -> None:
    if before:
        db_session.execute(insert(model), before)
    assert apply(db_session, model, records, **settings) == result
    assert_stored(db_session, model, after)


# ---- writing to the database ------------------------------------------------------


def test_new_coach_gets_person_and_coach_rows(db_session: Session) -> None:
    apply(db_session, Coach, [{"badge": "A1", "family_name": "Ng", "certified": True}])
    coach_id = db_session.scalars(select(Coach.id)).one()
    person = db_session.execute(select(Person.id, Person.type, Person.family_name)).one()
    assert tuple(person) == (coach_id, "coach", "Ng")


def test_composite_primary_key_rows_are_updated(db_session: Session) -> None:
    member_id = add_member(db_session)
    db_session.execute(insert(Tag), [{"id": 1}, {"id": 2}])
    db_session.execute(insert(Rating), [{"member_id": member_id, "tag_id": 1, "score": 3}])
    result = apply(
        db_session,
        Rating,
        [
            {"member_id": member_id, "tag_id": 1, "score": 4},
            {"member_id": member_id, "tag_id": 2, "score": 5},
        ],
    )
    assert result == UpdateResult(
        added=[(member_id, 2)], changes=[((member_id, 1), "score", 3, 4)]
    )
    assert_stored(db_session, Rating, {(member_id, 1): {"score": 4}, (member_id, 2): {"score": 5}})


def test_apply_leaves_the_transaction_to_the_caller(db_session: Session) -> None:
    apply(db_session, Member, [{"number": 1, "name": "Ann"}])
    assert db_session.in_transaction()
    db_session.rollback()
    assert count_rows(db_session, Member) == 0


# ---- how lookups are split up ----------------------------------------------------


@pytest.mark.parametrize(
    ("batching", "selects"),
    [
        (Batching(max_parameters=1000), 1),
        (Batching(max_parameters=4), 3),
        (Batching(max_parameters=1), 5),
        (Batching(max_parameters=1000, max_keys=2), 3),
    ],
    ids=["one-query", "two-keys-each", "one-key-each", "key-limit"],
)
def test_lookups_are_chunked(db_session: Session, batching: Batching, selects: int) -> None:
    # each key costs two parameters: its position and its value
    records = [{"number": n, "name": f"Member {n}"} for n in range(5)]
    with StatementLog(db_session) as log:
        result = apply(db_session, Member, records, batching=batching)
    assert len(result.added) == 5
    assert len(log.selects) == selects


def test_lookups_follow_the_databases_own_limits(db_session: Session) -> None:
    if db_session.get_bind().dialect.name != "sqlite":
        pytest.skip("only SQLite reports its limits")
    driver_connection = db_session.connection().connection.dbapi_connection
    assert isinstance(driver_connection, sqlite3.Connection)
    driver_connection.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 3)
    records = [{"id": n} for n in range(7)]
    with StatementLog(db_session) as log:
        result = apply(db_session, Tag, records)
    assert len(result.added) == 7
    assert len(log.selects) == 3


# ---- the database decides which stored row a key matches --------------------------


def test_case_insensitive_column_matches_other_spelling(db_session: Session) -> None:
    requires_sqlite(db_session)
    db_session.execute(insert(Label), [{"code": "ABC", "title": "old"}])
    result = apply(db_session, Label, [{"code": "abc", "title": "new"}])
    assert result == UpdateResult(changes=[(("abc",), "title", "old", "new")])
    assert_stored(db_session, Label, {("ABC",): {"title": "new"}})  # stored spelling kept


def test_keys_sharing_a_stored_row_are_rejected(db_session: Session) -> None:
    requires_sqlite(db_session)
    db_session.execute(insert(Label), [{"code": "ABC", "title": "old"}])
    result = apply(
        db_session,
        Label,
        [{"code": "abc", "title": "one"}, {"code": "Abc", "title": "two"}, {"code": "xyz"}],
    )
    assert result == UpdateResult(
        added=[("xyz",)], rejected=[(("abc",), SHARED_ROW), (("Abc",), SHARED_ROW)]
    )
    assert_stored(db_session, Label, {("ABC",): {"title": "old"}, ("xyz",): {"title": None}})


def test_text_key_matches_integer_column(db_session: Session) -> None:
    requires_sqlite(db_session)
    add_member(db_session, 7, name="Seven")
    result = apply(db_session, Member, [{"number": "7", "name": "Sven"}])
    assert result == UpdateResult(changes=[(("7",), "name", "Seven", "Sven")])
    assert count_rows(db_session, Member) == 1


# ---- nullable keys -------------------------------------------------------------------


@pytest.fixture
def member_id(db_session: Session) -> int:
    r"""The id of one member, which an Enrollment's foreign key requires."""
    return add_member(db_session)


def enrollment(member: int, start: date, end: date | None, **fields: Any) -> Record:
    return {"member_id": member, "start": start, "end": end, **fields}


def test_null_and_non_null_keys_are_matched(db_session: Session, member_id: int) -> None:
    db_session.execute(
        insert(Enrollment),
        [enrollment(member_id, START, None, note="a"), enrollment(member_id, START, END, note="b")],
    )
    result = apply(
        db_session,
        Enrollment,
        [
            enrollment(member_id, START, None, note="a2"),
            enrollment(member_id, START, END, note="b"),
            enrollment(member_id, LATER, None),
            enrollment(member_id, LATER, END),
        ],
        batching=Batching(max_parameters=1),
    )
    assert result == UpdateResult(
        added=[(member_id, LATER, None), (member_id, LATER, END)],
        changes=[((member_id, START, None), "note", "a", "a2")],
    )
    assert count_rows(db_session, Enrollment) == 4


def test_ambiguous_key_is_rejected_and_others_still_apply(
    db_session: Session, member_id: int
) -> None:
    open_enrollment = enrollment(member_id, START, None)
    # SQLite treats NULLs as distinct, so its unique constraint allows this
    db_session.execute(insert(Enrollment), [open_enrollment, open_enrollment])
    result = apply(db_session, Enrollment, [open_enrollment, enrollment(member_id, LATER, None)])
    assert result == UpdateResult(
        added=[(member_id, LATER, None)],
        rejected=[((member_id, START, None), AMBIGUOUS_KEY)],
    )
    assert count_rows(db_session, Enrollment) == 3


# ---- carried primary keys -------------------------------------------------------


def member_ids(session: Session) -> dict[int, int]:
    r"""Each stored Member's id, by number."""
    return dict(session.execute(select(Member.number, Member.id)).all())


def test_new_row_keeps_its_supplied_primary_key(db_session: Session) -> None:
    result = apply(
        db_session, Member, [{"number": 1, "id": 101, "name": "Ann"}, {"number": 2, "name": "Bo"}]
    )
    assert result == UpdateResult(added=[(1,), (2,)])
    ids = member_ids(db_session)
    assert ids[1] == 101
    assert ids[2] not in (None, 101)


def test_stored_primary_key_never_changes(db_session: Session) -> None:
    db_session.execute(insert(Member), [{"id": 101, "number": 1, "name": "Ann"}])
    result = apply(db_session, Member, [{"number": 1, "id": 102, "name": "Annie"}])
    assert result == UpdateResult(
        changes=[((1,), "name", "Ann", "Annie")], conflicts=[((1,), "id", 101, 102)]
    )
    assert member_ids(db_session) == {1: 101}


def test_matching_primary_key_is_neither_a_change_nor_a_conflict(db_session: Session) -> None:
    db_session.execute(insert(Member), [{"id": 101, "number": 1, "name": "Ann"}])
    assert apply(db_session, Member, [{"number": 1, "id": 101, "name": "Ann"}]) == UpdateResult()


def test_new_row_with_a_taken_primary_key_is_rejected(db_session: Session) -> None:
    db_session.execute(insert(Member), [{"id": 101, "number": 1, "name": "Ann"}])
    result = apply(
        db_session,
        Member,
        [{"number": 2, "id": 101, "name": "Bo"}, {"number": 3, "id": 103, "name": "Cy"}],
    )
    assert result == UpdateResult(added=[(3,)], rejected=[((2,), TAKEN_PRIMARY_KEY)])
    assert member_ids(db_session) == {1: 101, 3: 103}


def test_new_rows_sharing_a_primary_key_are_rejected(db_session: Session) -> None:
    result = apply(
        db_session,
        Member,
        [
            {"number": 1, "id": 7, "name": "Ann"},
            {"number": 2, "id": 7, "name": "Bo"},
            {"number": 3, "id": 8, "name": "Cy"},
        ],
    )
    assert result == UpdateResult(
        added=[(3,)], rejected=[((1,), SHARED_PRIMARY_KEY), ((2,), SHARED_PRIMARY_KEY)]
    )
    assert member_ids(db_session) == {3: 8}


def test_primary_key_lookups_are_chunked(db_session: Session) -> None:
    db_session.execute(insert(Member), [{"id": 102, "number": 9, "name": "Zed"}])
    records = [{"number": n, "id": 100 + n, "name": f"M{n}"} for n in (1, 2, 3)]
    result = apply(db_session, Member, records, batching=Batching(max_parameters=2))
    assert result == UpdateResult(added=[(1,), (3,)], rejected=[((2,), TAKEN_PRIMARY_KEY)])


def test_new_coach_keeps_its_supplied_id_in_both_tables(db_session: Session) -> None:
    apply(db_session, Coach, [{"badge": "A1", "id": 50, "family_name": "Ng", "certified": True}])
    assert tuple(db_session.execute(select(Person.id, Person.type)).one()) == (50, "coach")
    assert db_session.scalars(select(Coach.id)).one() == 50


def test_id_held_by_another_kind_of_person_is_taken(db_session: Session) -> None:
    db_session.execute(insert(Person), [{"id": 50, "type": "person", "family_name": "Lee"}])
    result = apply(
        db_session, Coach, [{"badge": "A1", "id": 50, "family_name": "Ng", "certified": True}]
    )
    assert result == UpdateResult(rejected=[(("A1",), TAKEN_PRIMARY_KEY)])
    assert count_rows(db_session, Coach) == 0
