## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.lookups and how Updater uses them."""

from __future__ import annotations

import gc
from datetime import date
from typing import Any

import pytest
from sqlalchemy import MetaData, insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from hercpysert import Batching, Inspector, Lookup, Lookups, Record, UpdateResult, Updater
from hercpysert.lookups import model_attribute

from .helpers.db import (
    Base,
    Coach,
    Enrollment,
    Label,
    Member,
    StatementLog,
    add_member,
    assert_stored,
)

START = date(2024, 8, 26)

BY_NUMBER = Lookup("member_id", Member.number, Member.id, source="member_number")
r"""Fill an Enrollment's ``member_id`` from a record's ``member_number``."""


def fill(session: Session, lookups: list[Lookup], records: list[Record], **kwargs: Any) -> Any:
    r"""Apply ``lookups`` for Enrollment to ``records``: the filled records and the rejected."""
    result = UpdateResult()
    filled = Lookups(Inspector(Enrollment), lookups, **kwargs)(session, records, result)
    return filled, result.rejected


# ---- naming attributes -------------------------------------------------------------


def test_model_attribute() -> None:
    assert model_attribute(Base, "Member.number") is Member.number
    assert model_attribute(Base, "Coach.family_name") is Coach.family_name


@pytest.mark.parametrize(
    ("dotted", "message"),
    [
        ("Member", "isn't of the form 'Model.field'"),
        (".number", "isn't of the form"),
        ("Member.", "isn't of the form"),
        ("Nobody.id", "no model named 'Nobody'"),
        ("Member.nope", "Member has no field 'nope'"),
        ("Member.metadata", "Member has no field 'metadata'"),
    ],
)
def test_model_attribute_refuses(dotted: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        model_attribute(Base, dotted)


@pytest.mark.filterwarnings("ignore:.*same class name")
def test_model_attribute_refuses_a_name_two_models_share() -> None:
    class TwinBase(DeclarativeBase):  # pylint: disable=too-few-public-methods
        r"""A registry of its own, where two classes can share a name."""

        metadata = MetaData()

    def twin(table: str) -> type[TwinBase]:
        class Twin(TwinBase):  # pylint: disable=too-few-public-methods
            r"""One of two classes named Twin."""

            __tablename__ = table
            id: Mapped[int] = mapped_column(primary_key=True)

        return Twin

    # The registry holds models by weak reference, so both must stay referenced:
    # otherwise garbage collection can drop the first before the second exists.
    twins = (twin("twin_a"), twin("twin_b"))
    gc.collect()
    with pytest.raises(ValueError, match="2 models named 'Twin'"):
        model_attribute(TwinBase, "Twin.id")
    assert twins[0] is not twins[1]


# ---- one Lookup ------------------------------------------------------------------


def test_match_and_result_must_be_on_one_model() -> None:
    with pytest.raises(ValueError, match="one model, not Member.number and Label.id"):
        Lookup("member_id", Member.number, Label.id)


def test_source_defaults_to_the_field() -> None:
    assert Lookup("member_id", Member.number, Member.id).reads == "member_id"
    assert BY_NUMBER.reads == "member_number"


def test_descriptions() -> None:
    assert BY_NUMBER.describe_missing(7) == "no Member with number 7"
    assert BY_NUMBER.describe_ambiguous("x") == "more than one Member with number 'x'"


def test_from_dict() -> None:
    entry = {
        "field": "member_id",
        "match": "Member.number",
        "result": "Member.id",
        "source": "member_number",
    }
    assert Lookup.from_dict(Base, entry) == BY_NUMBER
    del entry["source"]
    assert Lookup.from_dict(Base, entry) == Lookup("member_id", Member.number, Member.id)


@pytest.mark.parametrize(
    ("entry", "error", "message"),
    [
        ({"field": "member_id", "match": "Member.number"}, ValueError, r"needs \['result'\]"),
        (
            {"field": "x", "match": "Member.number", "result": "Member.id", "column": "y"},
            ValueError,
            r"unknown lookup keys \['column'\]",
        ),
        (
            {"field": "x", "match": "Member.numbr", "result": "Member.id"},
            ValueError,
            "Member has no field 'numbr'",
        ),
        ("Member.number", TypeError, "lookup must be a mapping"),
    ],
)
def test_from_dict_refuses(entry: Any, error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message):
        Lookup.from_dict(Base, entry)


# ---- a set of Lookups for one model -------------------------------------------------


def test_lookups_must_fill_fields_of_the_model() -> None:
    with pytest.raises(ValueError, match="fills Enrollment.member, which isn't a field"):
        Lookups(Inspector(Enrollment), [Lookup("member", Member.number, Member.id)])


def test_two_lookups_cannot_fill_one_field() -> None:
    with pytest.raises(ValueError, match="two lookups fill Enrollment.member_id"):
        Lookups(Inspector(Enrollment), [BY_NUMBER, BY_NUMBER])


def test_a_lookup_may_fill_a_primary_key() -> None:
    lookups = Lookups(Inspector(Enrollment), [Lookup("id", Member.number, Member.id)])
    assert lookups.lookups[0].field == "id"


# ---- filling records -----------------------------------------------------------------


def test_fills_the_field_and_keeps_the_source(db_session: Session) -> None:
    member = add_member(db_session, number=41)
    filled, rejected = fill(db_session, [BY_NUMBER], [{"member_number": 41, "start": START}])
    assert filled == [{"member_number": 41, "member_id": member, "start": START}]
    assert not rejected


def test_a_lookup_without_a_source_replaces_its_field(db_session: Session) -> None:
    member = add_member(db_session, number=41)
    lookup = Lookup("member_id", Member.number, Member.id)
    filled, _ = fill(db_session, [lookup], [{"member_id": 41}])
    assert filled == [{"member_id": member}]


def test_a_missing_value_rejects_the_record_as_given(db_session: Session) -> None:
    add_member(db_session, number=41)
    records = [{"member_number": 41}, {"member_number": 99, "note": "x"}]
    filled, rejected = fill(db_session, [BY_NUMBER], records)
    assert [r["member_number"] for r in filled] == [41]
    assert rejected == [({"member_number": 99, "note": "x"}, "no Member with number 99")]


def test_every_failed_lookup_is_given(db_session: Session) -> None:
    by_name = Lookup("note", Member.name, Member.nickname, source="member_name")
    records = [{"member_number": 99, "member_name": "Nobody"}]
    _, rejected = fill(db_session, [BY_NUMBER, by_name], records)
    assert rejected == [
        (records[0], "no Member with number 99; no Member with name 'Nobody'")
    ]


@pytest.mark.parametrize("blank", [None, "", "  "], ids=["none", "empty", "spaces"])
def test_a_blank_value_fills_the_field_with_none(db_session: Session, blank: Any) -> None:
    filled, rejected = fill(db_session, [BY_NUMBER], [{"member_number": blank}])
    assert filled == [{"member_number": blank, "member_id": None}]
    assert not rejected


def test_values_are_stripped_first(db_session: Session) -> None:
    add_member(db_session, number=41, name="Ann")
    by_name = Lookup("note", Member.name, Member.number, source="member_name")
    filled, _ = fill(db_session, [by_name], [{"member_name": "  Ann "}])
    assert filled[0]["note"] == 41


def test_rows_that_disagree_make_a_value_ambiguous(db_session: Session) -> None:
    add_member(db_session, number=1, name="Ann")
    add_member(db_session, number=2, name="Ann")
    by_name = Lookup("note", Member.name, Member.number, source="member_name")
    _, rejected = fill(db_session, [by_name], [{"member_name": "Ann"}])
    assert rejected == [({"member_name": "Ann"}, "more than one Member with name 'Ann'")]


def test_rows_that_agree_are_not_ambiguous(db_session: Session) -> None:
    add_member(db_session, number=1, name="Ann", nickname="A")
    add_member(db_session, number=2, name="Ann", nickname="A")
    by_name = Lookup("note", Member.name, Member.nickname, source="member_name")
    filled, _ = fill(db_session, [by_name], [{"member_name": "Ann"}])
    assert filled[0]["note"] == "A"


def test_the_database_decides_what_matches(db_session: Session) -> None:
    if db_session.get_bind().dialect.name != "sqlite":
        pytest.skip("relies on SQLite's NOCASE collation")
    db_session.execute(insert(Label), [{"code": "ABC", "title": "Alphabet"}])
    by_code = Lookup("note", Label.code, Label.title, source="label")
    filled, _ = fill(db_session, [by_code], [{"label": "abc"}])
    assert filled[0]["note"] == "Alphabet"


def test_a_joined_inheritance_model_can_be_searched(db_session: Session) -> None:
    db_session.add(Coach(badge="C7", family_name="Ng", certified=True))
    db_session.flush()
    by_badge = Lookup("note", Coach.badge, Coach.family_name, source="badge")
    filled, _ = fill(db_session, [by_badge], [{"badge": "C7"}])
    assert filled[0]["note"] == "Ng"


@pytest.mark.parametrize(
    ("max_parameters", "selects"),
    [(1000, 1), (4, 3), (2, 5)],
    ids=["one-query", "two-values-each", "one-value-each"],
)
def test_lookups_are_chunked(db_session: Session, max_parameters: int, selects: int) -> None:
    records = [{"member_number": n} for n in range(5)] * 2
    with StatementLog(db_session) as log:
        _, rejected = fill(
            db_session, [BY_NUMBER], records, batching=Batching(max_parameters)
        )
    assert len(rejected) == 10
    assert len(log.selects) == selects


# ---- in an Updater -----------------------------------------------------------------


def test_updater_fills_key_fields_before_consolidating(db_session: Session) -> None:
    member = add_member(db_session, number=41)
    updater = Updater.for_model(Enrollment, lookups=[BY_NUMBER])
    records = [
        {"member_number": 41, "start": START, "note": "old"},
        {"member_number": " 41", "start": START, "note": "new"},
    ]
    result = updater.run(db_session, records)
    assert result == UpdateResult(added=[(member, START, None)])
    assert_stored(db_session, Enrollment, {(member, START, None): {"note": "new"}})


def test_updater_lists_lookup_rejections_first(db_session: Session) -> None:
    updater = Updater.for_model(Enrollment, lookups=[BY_NUMBER])
    records = [{"start": START}, {"member_number": 99, "start": START}]
    result = updater.run(db_session, records)
    assert result.rejected == [
        ({"member_number": 99, "start": START}, "no Member with number 99"),
        ({"start": START, "member_id": None}, "no usable key"),
    ]


def test_updater_without_lookups_has_none() -> None:
    assert not Updater.for_model(Enrollment).screens


def test_updater_from_dict_reads_lookups() -> None:
    entry = {"field": "member_id", "match": "Member.number", "result": "Member.id"}
    updater = Updater.from_dict(Enrollment, {"lookups": [entry]})
    (lookups,) = updater.screens
    assert isinstance(lookups, Lookups)
    assert lookups.lookups == (Lookup("member_id", Member.number, Member.id),)


def test_updater_from_dict_notes_which_lookup_is_wrong() -> None:
    entries = [
        {"field": "member_id", "match": "Member.number", "result": "Member.id"},
        {"field": "note", "match": "Member.nam", "result": "Member.id"},
    ]
    with pytest.raises(ValueError, match="Member has no field 'nam'") as caught:
        Updater.from_dict(Enrollment, {"lookups": entries})
    assert caught.value.__notes__ == ["in lookups[1]"]


def test_updater_lookups_must_be_for_its_model() -> None:
    updater = Updater.for_model(Enrollment)
    lookups = Lookups(Inspector(Member), [Lookup("nickname", Member.name, Member.nickname)])
    with pytest.raises(ValueError, match="Lookups are for Member but Upsert is for Enrollment"):
        Updater(updater.consolidator, updater.upsert, (lookups,))


def test_lookups_add_to_rejections_already_in_the_result(db_session: Session) -> None:
    result = UpdateResult(rejected=[({"x": 1}, "earlier")])
    lookups = Lookups(Inspector(Enrollment), [BY_NUMBER])
    assert not lookups(db_session, [{"member_number": 99}], result)
    assert result.rejected == [
        ({"x": 1}, "earlier"),
        ({"member_number": 99}, "no Member with number 99"),
    ]
