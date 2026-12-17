## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.updater.Updater.

The orchestration tests replace both halves with autospec mocks; the
end-to-end tests run real ones against the test database.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from unittest.mock import create_autospec

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from hercpysert import (
    Add,
    Batching,
    Lookup,
    Lookups,
    Record,
    CaseInsensitive,
    Concatenate,
    Consolidator,
    FieldSettings,
    Ignore,
    Inspector,
    LogicalOr,
    Review,
    UpdateResult,
    Updater,
    Upsert,
)

from .helpers.db import Coach, Enrollment, Member, add_member, assert_stored, count_rows

# ---- construction -------------------------------------------------------------


def test_for_model_shares_one_inspector_and_settings() -> None:
    settings = {"visits": FieldSettings(Add())}
    batching = Batching(max_parameters=50)
    updater = Updater.for_model(Member, settings, {"visits": 0}, batching=batching)
    assert updater.consolidator.inspector is updater.upsert.inspector
    assert updater.consolidator.inspector.model is Member
    assert updater.consolidator.field_settings == updater.upsert.field_settings
    assert updater.upsert.defaults == {"visits": 0}
    assert updater.upsert.batching is batching


def test_halves_must_share_a_model() -> None:
    with pytest.raises(ValueError, match="Consolidator is for Member but Upsert is for Coach"):
        Updater(Consolidator(Inspector(Member)), Upsert(Inspector(Coach)))


def test_halves_must_share_field_settings() -> None:
    inspector = Inspector(Member)
    with pytest.raises(ValueError, match="have different field settings"):
        Updater(
            Consolidator(inspector, {"visits": FieldSettings(Add())}),
            Upsert(inspector),
        )


def test_separate_inspectors_of_one_model_are_fine() -> None:
    settings = {"name": FieldSettings(comparer=CaseInsensitive())}
    updater = Updater(
        Consolidator(Inspector(Member), settings), Upsert(Inspector(Member), settings)
    )
    assert updater.upsert.inspector.model is Member


def test_bad_settings_fail_before_any_records() -> None:
    with pytest.raises(ValueError, match="key field"):
        Updater.for_model(Member, {"number": FieldSettings(Add())})


def test_from_dict_matches_for_model() -> None:
    updater = Updater.from_dict(
        Member,
        {
            "field_settings": {
                "visits": {"combiner": "Add"},
                "name": {"comparer": "CaseInsensitive"},
            },
            "defaults": {"visits": 0},
            "batching": {"max_parameters": 50, "max_keys": 10},
        },
    )
    expected = Updater.for_model(
        Member,
        {"visits": FieldSettings(Add()), "name": FieldSettings(comparer=CaseInsensitive())},
        {"visits": 0},
    )
    assert updater.upsert.field_settings == expected.upsert.field_settings
    assert updater.upsert.defaults == {"visits": 0}
    assert updater.upsert.batching == Batching(max_parameters=50, max_keys=10)


@pytest.mark.parametrize(
    ("batching", "error", "message"),
    [
        ({"max_parameters": 0}, ValueError, "must be at least 1"),
        ({"max_params": 10}, ValueError, r"unknown batching keys \['max_params'\]"),
        ({"max_keys": 10}, TypeError, "max_parameters"),
        (500, TypeError, "batching must be a mapping"),
    ],
)
def test_from_dict_notes_bad_batching(batching: Any, error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message) as caught:
        Updater.from_dict(Member, {"batching": batching})
    assert caught.value.__notes__ == ["in batching"]


def test_from_dict_with_nothing_is_for_model() -> None:
    updater = Updater.from_dict(Member, {})
    expected = Updater.for_model(Member)
    assert updater.upsert.field_settings == expected.upsert.field_settings
    assert not updater.upsert.defaults
    assert updater.upsert.batching is None


def test_from_dict_refuses_unknown_keys() -> None:
    with pytest.raises(ValueError, match=r"unknown Updater settings keys \['default'\]"):
        Updater.from_dict(Member, {"default": {"visits": 0}})


def test_from_dict_refuses_a_non_mapping() -> None:
    with pytest.raises(TypeError, match="must be a mapping, not list"):
        Updater.from_dict(Member, [])  # type: ignore[arg-type]


def test_from_dict_notes_where_a_name_is_wrong() -> None:
    with pytest.raises(ValueError, match="no combiner named 'Sum'") as caught:
        Updater.from_dict(Member, {"field_settings": {"visits": {"combiner": "Sum"}}})
    assert caught.value.__notes__ == ["in combiner", "in field_settings.visits"]


def test_from_dict_settings_are_checked_against_the_model() -> None:
    with pytest.raises(ValueError, match="key field"):
        Updater.from_dict(Member, {"field_settings": {"number": {"combiner": "Add"}}})


def test_for_model_checks_the_fields_named() -> None:
    Updater.for_model(Member, fields=["number", "name", "visits"])
    with pytest.raises(ValueError, match=r"Member\.nmae \(did you mean name"):
        Updater.for_model(Member, fields=["number", "nmae"])


def test_from_dict_checks_the_fields_named() -> None:
    Updater.from_dict(Member, {"fields": ["number", "name"]})
    with pytest.raises(ValueError, match=r"Member\.vists \(did you mean visits"):
        Updater.from_dict(Member, {"fields": ["vists"]})


# ---- orchestration ----------------------------------------------------------------


def mock_parts() -> tuple[Any, Any]:
    r"""An autospec Consolidator and Upsert for Member."""
    consolidator = create_autospec(Consolidator, instance=True)
    upsert = create_autospec(Upsert, instance=True)
    # instance attributes are invisible to autospec, so set them directly
    consolidator.inspector = upsert.inspector = Inspector(Member)
    consolidator.field_settings = upsert.field_settings = {}
    return consolidator, upsert


def test_run_adds_each_step_to_one_result_in_order() -> None:
    consolidator, upsert = mock_parts()
    merged = {(1,): {"number": 1}}
    within = ((1,), "name", "Ann", "Bo")
    consolidator.consolidate.return_value = (merged, [{"name": "x"}, {"name": "y"}], [within])
    stored = ((1,), "name", "Annie", "Ann")

    def apply(_session: Any, _merged: Any, result: UpdateResult) -> UpdateResult:
        result.added.append((1,))
        result.rejected.append(((2,), "why"))
        result.conflicts.append(stored)
        return result

    upsert.apply.side_effect = apply

    def screen(_session: Any, records: Any, result: UpdateResult) -> list[Record]:
        kept = []
        for record in records:
            if record.get("number") == 0:
                result.rejected.append((record, "screened out"))
            else:
                kept.append({**record, "screened": True})
        return kept

    session = create_autospec(Session, instance=True)
    records = [{"number": 0}, {"number": 1}]

    result = Updater(consolidator, upsert, (screen,)).run(session, records)

    consolidator.consolidate.assert_called_once_with([{"number": 1, "screened": True}])
    upsert.apply.assert_called_once_with(session, merged, result)
    assert result == UpdateResult(
        added=[(1,)],
        rejected=[
            ({"number": 0}, "screened out"),
            ({"name": "x"}, "no usable key"),
            ({"name": "y"}, "no usable key"),
            ((2,), "why"),
        ],
        conflicts=[within, stored],
    )


def test_screens_run_in_order_each_on_what_the_last_kept() -> None:
    consolidator, upsert = mock_parts()
    consolidator.consolidate.return_value = ({}, [], [])
    upsert.apply.side_effect = lambda _session, _merged, result: result
    seen: list[list[Record]] = []

    def doubler(_session: Any, records: Any, _result: UpdateResult) -> list[Record]:
        records = list(records)
        seen.append(records)
        return [r for record in records for r in (record, dict(record))]

    def counter(_session: Any, records: Any, _result: UpdateResult) -> list[Record]:
        records = list(records)
        seen.append(records)
        return records

    Updater(consolidator, upsert, (doubler, counter)).run(
        create_autospec(Session, instance=True), [{"number": 1}]
    )
    assert [len(batch) for batch in seen] == [1, 2]


def test_for_model_puts_screens_before_lookups() -> None:
    def screen(_session: Any, records: Any, _result: UpdateResult) -> Any:
        return records

    lookup = Lookup("member_id", Member.number, Member.id)
    updater = Updater.for_model(Enrollment, screens=[screen], lookups=[lookup])
    assert updater.screens[0] is screen
    assert isinstance(updater.screens[1], Lookups)


def test_upsert_apply_makes_a_result_if_none_is_given(db_session: Session) -> None:
    upsert = Upsert(Inspector(Member))
    result = upsert.apply(db_session, {(1,): {"number": 1, "name": "Ann"}})
    assert result == UpdateResult(added=[(1,)])


# ---- end to end ----------------------------------------------------------------------


def test_several_files_in_one_run(db_session: Session) -> None:
    updater = Updater.for_model(
        Coach,
        {
            "badge": FieldSettings(comparer=CaseInsensitive()),
            "certified": FieldSettings(LogicalOr()),
        },
        defaults={"certified": False},
    )
    file_2024 = [{"badge": "a1", "family_name": "Ng", "certified": True}]
    file_2025 = [
        {"badge": "A1", "family_name": "Ngo", "certified": False},
        {"badge": "B2", "family_name": "Lee", "certified": ""},
        {"badge": " ", "family_name": "Nobody"},
    ]
    result = updater.run(db_session, [*file_2024, *file_2025])
    assert result == UpdateResult(
        added=[("a1",), ("B2",)],
        rejected=[({"badge": " ", "family_name": "Nobody"}, "no usable key")],
    )
    assert_stored(
        db_session,
        Coach,
        {
            ("a1",): {"family_name": "Ngo", "certified": True},
            ("B2",): {"family_name": "Lee", "certified": False},
        },
    )


def test_running_again_reports_only_changes(db_session: Session) -> None:
    updater = Updater.for_model(Member, {"visits": FieldSettings(Add())})
    updater.run(db_session, [{"number": 1, "name": "Ann", "visits": 2}])
    result = updater.run(db_session, [{"number": 1, "name": "Ann", "visits": 3}])
    assert result == UpdateResult(changes=[((1,), "visits", 2, 5)])


SPLIT_SETTINGS = {
    "name": FieldSettings(Ignore()),
    "nickname": FieldSettings(Concatenate("; ")),
    "visits": FieldSettings(Add()),
    "active": FieldSettings(LogicalOr()),
}
SPLIT_FILES = [
    [{"number": 1, "name": "Ann", "visits": 2, "active": True}],
    [{"number": 1, "name": "Annie", "nickname": "A", "visits": 3, "active": False},
     {"number": 2, "name": "Bo", "visits": 1, "active": False}],
    [{"number": 1, "nickname": "Al", "visits": "", "active": ""},
     {"number": 2, "name": "Bob", "visits": 4, "active": True}],
]
SPLIT_AFTER = {
    (1,): {"name": "Ann", "nickname": "A; Al", "visits": 5, "active": True},
    (2,): {"name": "Bo", "nickname": None, "visits": 5, "active": True},
}


def test_files_in_one_run(db_session: Session) -> None:
    updater = Updater.for_model(Member, SPLIT_SETTINGS)
    updater.run(db_session, [r for file in SPLIT_FILES for r in file])
    assert_stored(db_session, Member, SPLIT_AFTER)


def test_files_in_separate_runs_match_one_run(db_session: Session) -> None:
    updater = Updater.for_model(Member, SPLIT_SETTINGS)
    for file in SPLIT_FILES:
        updater.run(db_session, file)
    assert_stored(db_session, Member, SPLIT_AFTER)


def test_reloading_a_file_counts_it_again_with_add(db_session: Session) -> None:
    updater = Updater.for_model(
        Member, {"visits": FieldSettings(Add()), "active": FieldSettings(LogicalOr())}
    )
    file = [{"number": 1, "name": "Ann", "visits": 2, "active": True}]
    updater.run(db_session, file)
    result = updater.run(db_session, file)
    # LogicalOr gives the same row; Add counts the visits twice
    assert result == UpdateResult(changes=[((1,), "visits", 2, 4)])


def test_open_enrollment_matches_across_runs(db_session: Session) -> None:
    member_id = add_member(db_session)
    updater = Updater.for_model(Enrollment)
    first = {"member_id": member_id, "start": date(2024, 8, 26), "end": "", "note": "a"}
    updater.run(db_session, [first])
    result = updater.run(db_session, [{**first, "note": "b"}])
    assert result == UpdateResult(
        changes=[((member_id, date(2024, 8, 26), None), "note", "a", "b")]
    )
    assert count_rows(db_session, Enrollment) == 1


def test_review_reports_conflicts_within_the_batch_and_with_stored_rows(
    db_session: Session,
) -> None:
    updater = Updater.for_model(Member, {"name": FieldSettings(Review())})
    updater.run(db_session, [{"number": 1, "name": "Ann"}])
    result = updater.run(
        db_session,
        [
            {"number": 1, "name": "Annie"},
            {"number": 1, "name": "Anne"},
            {"number": 2, "name": "Bo"},
            {"number": 2, "name": "Bob"},
        ],
    )
    assert result == UpdateResult(
        added=[(2,)],
        conflicts=[
            ((1,), "name", "Annie", "Anne"),
            ((2,), "name", "Bo", "Bob"),
            ((1,), "name", "Ann", "Annie"),
        ],
    )
    assert_stored(db_session, Member, {(1,): {"name": "Ann"}, (2,): {"name": "Bo"}})


# ---- carried primary keys -------------------------------------------------------

ID_FILES = [
    [{"number": 1, "id": 101, "name": "Ann"}, {"number": 1, "id": 111, "name": "Ann"}],
    [{"number": 1, "id": 121, "name": "Ann"}, {"number": 2, "id": 102, "name": "Bo"}],
]


def stored_ids(session: Session) -> dict[int, int]:
    return dict(session.execute(select(Member.number, Member.id)).all())


def test_supplied_ids_are_kept_across_runs(db_session: Session) -> None:
    updater = Updater.for_model(Member)
    first, second = (updater.run(db_session, rows) for rows in ID_FILES)
    assert first == UpdateResult(added=[(1,)], conflicts=[((1,), "id", 101, 111)])
    assert second == UpdateResult(added=[(2,)], conflicts=[((1,), "id", 101, 121)])
    assert stored_ids(db_session) == {1: 101, 2: 102}


def test_supplied_ids_in_one_run_match_separate_runs(db_session: Session) -> None:
    result = Updater.for_model(Member).run(db_session, [r for rows in ID_FILES for r in rows])
    assert result == UpdateResult(
        added=[(1,), (2,)], conflicts=[((1,), "id", 101, 111), ((1,), "id", 101, 121)]
    )
    assert stored_ids(db_session) == {1: 101, 2: 102}
