## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.references.ReferenceCheck and how Upsert uses it."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Session

from hercpysert import Batching, Inspector, Record, ReferenceCheck, UpdateResult, Updater, Upsert

from .helpers.db import (
    Award,
    Enrollment,
    Label,
    Member,
    Rating,
    StatementLog,
    Tag,
    add_member,
    assert_stored,
    count_rows,
    keyed,
)

START = date(2024, 8, 26)


def apply(
    session: Session, model: type[DeclarativeBase], records: list[Record], **settings: Any
) -> UpdateResult:
    r"""Run a new Upsert for ``model`` over ``records``."""
    return Upsert(Inspector(model), **settings).apply(session, keyed(model, records))


def store_rating(session: Session, member_id: int, tag_id: int = 1) -> None:
    r"""Store a Tag and a Rating of it by ``member_id``."""
    session.execute(insert(Tag), [{"id": tag_id}])
    session.execute(insert(Rating), [{"member_id": member_id, "tag_id": tag_id, "score": 3}])


# ---- what is rejected -------------------------------------------------------------


def test_a_missing_parent_rejects_only_its_record(db_session: Session) -> None:
    member = add_member(db_session)
    records = [
        {"member_id": member, "start": START},
        {"member_id": 99, "start": START},
    ]
    result = apply(db_session, Enrollment, records)
    assert result == UpdateResult(
        added=[(member, START, None)],
        rejected=[((99, START, None), "no Member with id 99")],
    )
    assert count_rows(db_session, Enrollment) == 1


def test_a_stored_row_is_not_updated_to_a_missing_parent(db_session: Session) -> None:
    apply(db_session, Award, [{"name": "best"}])
    result = apply(db_session, Award, [{"name": "best", "previous_id": 99}])
    assert result.rejected == [(("best",), "no Award with id 99")]
    assert_stored(db_session, Award, {("best",): {"previous_id": None}})


def test_every_missing_reference_is_given(db_session: Session) -> None:
    result = apply(db_session, Rating, [{"member_id": 8, "tag_id": 9, "score": 1}])
    assert result.rejected == [((8, 9), "no Member with id 8; no Tag with id 9")]


def test_records_sharing_a_missing_value_are_all_rejected(db_session: Session) -> None:
    records = [{"member_id": 99, "start": START}, {"member_id": 99, "start": date(2025, 1, 6)}]
    result = apply(db_session, Enrollment, records)
    assert [reason for _, reason in result.rejected] == ["no Member with id 99"] * 2


def test_rejections_come_before_other_problems(db_session: Session) -> None:
    records = [{"name": "orphan", "previous_id": 99}, {"name": "fine"}]
    result = apply(db_session, Award, records)
    assert result.rejected == [(("orphan",), "no Award with id 99")]
    assert result.added == [("fine",)]


# ---- what is checked ----------------------------------------------------------------


def test_a_two_column_reference_is_checked_as_a_whole(db_session: Session) -> None:
    member = add_member(db_session)
    store_rating(db_session, member, tag_id=1)
    db_session.execute(insert(Tag), [{"id": 2}])
    records = [
        {"name": "rated", "member_id": member, "tag_id": 1},
        # each value is stored, but not together
        {"name": "unrated", "member_id": member, "tag_id": 2},
    ]
    result = apply(db_session, Award, records)
    assert result.added == [("rated",)]
    assert result.rejected == [
        (("unrated",), f"no Rating with (member_id, tag_id) ({member}, 2)")
    ]


@pytest.mark.parametrize(
    "record",
    [
        {"name": "partial", "member_id": 99},
        {"name": "blank", "previous_id": ""},
        {"name": "none", "label_code": None},
    ],
    ids=["part-of-two-columns", "blank", "none"],
)
def test_blank_and_partial_references_are_not_checked(
    db_session: Session, record: Record
) -> None:
    # through an Updater, whose Consolidator drops blank values, as in real use
    result = Updater.for_model(Award).run(db_session, [record])
    assert not result.rejected
    assert result.added == [(record["name"],)]


def test_the_database_decides_what_matches(db_session: Session) -> None:
    if db_session.get_bind().dialect.name != "sqlite":
        pytest.skip("relies on SQLite's NOCASE collation")
    db_session.execute(insert(Label), [{"code": "ABC"}])
    result = apply(db_session, Award, [{"name": "cased", "label_code": "abc"}])
    assert not result.rejected


def test_a_record_cannot_refer_to_another_in_the_same_batch(db_session: Session) -> None:
    records = [{"name": "first", "id": 1}, {"name": "second", "previous_id": 1}]
    first_run = apply(db_session, Award, records)
    assert first_run.added == [("first",)]
    assert first_run.rejected == [(("second",), "no Award with id 1")]

    second_run = apply(db_session, Award, records)
    assert second_run.added == [("second",)]


def test_a_model_without_foreign_keys_sends_no_extra_query(db_session: Session) -> None:
    with StatementLog(db_session) as log:
        apply(db_session, Member, [{"number": 1, "name": "Ann"}])
    assert len(log.selects) == 1


# ---- turning it off ----------------------------------------------------------------


def test_check_references_false_leaves_it_to_the_database(db_session: Session) -> None:
    upsert = Upsert(Inspector(Enrollment), check_references=False)
    assert upsert.reference_check is None
    with pytest.raises(IntegrityError):
        upsert.apply(db_session, keyed(Enrollment, [{"member_id": 99, "start": START}]))


@pytest.mark.parametrize("check", [True, False])
def test_updater_passes_check_references_on(check: bool) -> None:
    by_args = Updater.for_model(Enrollment, check_references=check)
    by_dict = Updater.from_dict(Enrollment, {"check_references": check})
    assert (by_args.upsert.reference_check is not None) is check
    assert (by_dict.upsert.reference_check is not None) is check


# ---- ReferenceCheck on its own ----------------------------------------------------


@pytest.mark.parametrize(
    ("max_parameters", "selects"),
    [(1000, 1), (4, 3), (1, 5)],
    ids=["one-query", "two-values-each", "one-value-each"],
)
def test_lookups_are_chunked(db_session: Session, max_parameters: int, selects: int) -> None:
    check = ReferenceCheck(Inspector(Award).references[2:], Batching(max_parameters))
    records = {(f"a{n}",): {"name": f"a{n}", "previous_id": n} for n in range(5)}
    with StatementLog(db_session) as log:
        problems = check.problems(db_session, records)
    assert len(problems) == 5
    assert len(log.selects) == selects


def test_problems_keep_the_records_order(db_session: Session) -> None:
    check = ReferenceCheck(Inspector(Award).references)
    records = {
        ("z",): {"name": "z", "previous_id": 1},
        ("a",): {"name": "a", "label_code": "x"},
        ("m",): {"name": "m"},
    }
    assert list(check.problems(db_session, records)) == [("z",), ("a",)]
