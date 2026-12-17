## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.plan and Updater.needs."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session

from hercpysert import Lookup, Plan, Record, Step, UpdateResult, Updater

from .helpers.db import (
    Award,
    Coach,
    Enrollment,
    Label,
    Member,
    Person,
    Rating,
    Tag,
    assert_stored,
)

START = date(2024, 8, 26)

BY_NUMBER = Lookup("member_id", Member.number, Member.id, source="member_number")
BY_FAMILY_NAME = Lookup("note", Person.family_name, Person.given_name, source="family_name")
NICKNAME_BY_FAMILY_NAME = Lookup(
    "nickname", Person.family_name, Person.given_name, source="family_name"
)
NICKNAME_BY_NOTE = Lookup("nickname", Enrollment.note, Enrollment.note, source="note")


def none() -> list[Record]:
    r"""A step with no records."""
    return []


def passes(_session: Session, records: Iterable[Record], _result: UpdateResult) -> Any:
    r"""A screen that lets every record through."""
    return records


def step(name: str, updater: Updater, after: tuple[str, ...] = ()) -> Step:
    r"""A step that has no records, for tests of ordering."""
    return Step(name, updater, none, after)


# ---- what an Updater needs -----------------------------------------------------------


@pytest.mark.parametrize(
    ("updater", "expected"),
    [
        (Updater.for_model(Member), set()),
        (Updater.for_model(Enrollment), {Member}),
        (Updater.for_model(Rating), {Member, Tag}),
        # its own model is included
        (Updater.for_model(Award), {Rating, Label, Award}),
        # the link to the parent table isn't a need
        (Updater.for_model(Coach), set()),
        (Updater.for_model(Member, lookups=[NICKNAME_BY_FAMILY_NAME]), {Person}),
        (Updater.for_model(Enrollment, lookups=[BY_NUMBER]), {Member}),
        (Updater.for_model(Enrollment, check_references=False), {Member}),
        # other screens are opaque
        (Updater.for_model(Member, screens=[passes]), set()),
    ],
    ids=[
        "nothing",
        "foreign-key",
        "two-foreign-keys",
        "itself-too",
        "inheritance-link",
        "lookup",
        "lookup-and-foreign-key",
        "unchecked-foreign-key",
        "other-screen",
    ],
)
def test_needs(updater: Updater, expected: set[type[Any]]) -> None:
    assert updater.needs == expected


def test_model() -> None:
    assert Updater.for_model(Coach).model is Coach


# ---- ordering ------------------------------------------------------------------------


def test_steps_follow_the_models_they_need() -> None:
    plan = Plan(
        [
            step("enrollments", Updater.for_model(Enrollment)),
            step("members", Updater.for_model(Member)),
        ]
    )
    assert plan.names == ["members", "enrollments"]


def test_independent_steps_keep_the_order_given() -> None:
    plan = Plan([step("tags", Updater.for_model(Tag)), step("members", Updater.for_model(Member))])
    assert plan.names == ["tags", "members"]


def test_a_longer_chain_and_a_bystander() -> None:
    plan = Plan(
        [
            step("awards", Updater.for_model(Award)),
            step("labels", Updater.for_model(Label)),
            step("ratings", Updater.for_model(Rating)),
            step("tags", Updater.for_model(Tag)),
            step("members", Updater.for_model(Member)),
        ]
    )
    assert plan.names == ["labels", "tags", "members", "ratings", "awards"]


def test_a_subclass_step_counts_as_writing_its_base_class() -> None:
    plan = Plan(
        [
            step("enrollments", Updater.for_model(Enrollment, lookups=[BY_FAMILY_NAME])),
            step("coaches", Updater.for_model(Coach)),
        ]
    )
    assert plan.names == ["coaches", "enrollments"]


def test_every_step_writing_a_needed_model_goes_first() -> None:
    plan = Plan(
        [
            step("enrollments", Updater.for_model(Enrollment)),
            step("members-2024", Updater.for_model(Member)),
            step("members-2025", Updater.for_model(Member)),
        ]
    )
    assert plan.names == ["members-2024", "members-2025", "enrollments"]
    assert plan.depends_on(plan.steps[0]) == {"members-2024", "members-2025"}


def test_a_model_no_step_writes_is_taken_as_loaded() -> None:
    plan = Plan([step("enrollments", Updater.for_model(Enrollment))])
    assert plan.names == ["enrollments"]


def test_after_adds_dependencies_that_needs_cannot_see() -> None:
    plan = Plan(
        [
            step("members", Updater.for_model(Member), after=("tags",)),
            step("tags", Updater.for_model(Tag)),
        ]
    )
    assert plan.names == ["tags", "members"]


@pytest.mark.parametrize(
    ("steps", "message"),
    [
        (
            [step("a", Updater.for_model(Tag)), step("a", Updater.for_model(Member))],
            r"different names; these repeat: \['a'\]",
        ),
        (
            [step("a", Updater.for_model(Tag), after=("b",))],
            r"step 'a' follows unknown steps \['b'\]",
        ),
        ([step("a", Updater.for_model(Tag), after=("a",))], "step 'a' can't follow itself"),
        (
            [
                step("tags", Updater.for_model(Tag)),
                step("members", Updater.for_model(Member, lookups=[NICKNAME_BY_NOTE])),
                step("enrollments", Updater.for_model(Enrollment)),
            ],
            r"each depend on another, so none can go first: \['members', 'enrollments'\]",
        ),
    ],
    ids=["duplicate-names", "unknown-after", "self-after", "cycle"],
)
def test_plans_that_cannot_run_are_refused(steps: list[Step], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Plan(steps)


# ---- running -----------------------------------------------------------------------


class Source:  # pylint: disable=too-few-public-methods  # a callable record source
    r"""Records for a step, noting when they are asked for."""

    def __init__(self, name: str, records: list[Record], calls: list[str]) -> None:
        self.name = name
        self.records = records
        self.calls = calls

    def __call__(self) -> Iterable[Record]:
        self.calls.append(self.name)
        return iter(self.records)


def sources(calls: list[str]) -> tuple[Callable[[], Iterable[Record]], ...]:
    r"""A member and an enrollment that refers to that member by number."""
    return (
        Source("members", [{"number": 41, "name": "Ann"}], calls),
        Source("enrollments", [{"member_number": 41, "start": START}], calls),
    )


ENROLLMENTS_BY_NUMBER = Updater.for_model(Enrollment, lookups=[BY_NUMBER])


def test_later_steps_see_what_earlier_steps_wrote(db_session: Session) -> None:
    calls: list[str] = []
    members, enrollments = sources(calls)
    plan = Plan(
        [
            Step("enrollments", ENROLLMENTS_BY_NUMBER, enrollments),
            Step("members", Updater.for_model(Member), members),
        ]
    )
    results = dict(plan.run(db_session))
    assert list(results) == ["members", "enrollments"]
    assert results["members"] == UpdateResult(added=[(41,)])
    assert len(results["enrollments"].added) == 1
    assert not results["enrollments"].rejected
    member_id = results["enrollments"].added[0][0]
    assert_stored(db_session, Enrollment, {(member_id, START, None): {}})


def test_records_are_read_only_when_their_step_runs(db_session: Session) -> None:
    calls: list[str] = []
    members, enrollments = sources(calls)
    plan = Plan(
        [
            Step("members", Updater.for_model(Member), members),
            Step("enrollments", ENROLLMENTS_BY_NUMBER, enrollments),
        ]
    )
    assert not calls
    running = plan.run(db_session)
    name, _ = next(running)
    assert name == "members"
    assert calls == ["members"]
    running.close()  # the caller stops: the enrollments are never read
    assert calls == ["members"]
