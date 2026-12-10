## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.updater.Updater.

The orchestration tests replace both halves with autospec mocks; the
end-to-end tests run real ones against the test database.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import create_autospec

import pytest
from sqlalchemy.orm import Session

from hercpysert import (
    Add,
    CaseInsensitive,
    Consolidator,
    FieldSettings,
    Inspector,
    LogicalOr,
    UpdateResult,
    Updater,
    Upsert,
)

from .helpers.db import Coach, Enrollment, Member, add_member, assert_stored, count_rows

# ---- construction -------------------------------------------------------------


def test_for_model_shares_one_inspector_and_settings() -> None:
    settings = {"visits": FieldSettings(Add())}
    updater = Updater.for_model(Member, settings, {"visits": 0}, 50)
    assert updater.consolidator.inspector is updater.upsert.inspector
    assert updater.consolidator.inspector.model is Member
    assert updater.consolidator.field_settings == updater.upsert.field_settings
    assert updater.upsert.defaults == {"visits": 0}
    assert updater.upsert.chunk_size == 50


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


# ---- orchestration ----------------------------------------------------------------


def test_run_passes_merged_records_and_lists_unkeyed_ones_first() -> None:
    consolidator = create_autospec(Consolidator, instance=True)
    upsert = create_autospec(Upsert, instance=True)
    # instance attributes are invisible to autospec, so set them directly
    consolidator.inspector = upsert.inspector = Inspector(Member)
    consolidator.field_settings = upsert.field_settings = {}
    merged = {(1,): {"number": 1}}
    consolidator.consolidate.return_value = (merged, [{"name": "x"}, {"name": "y"}])
    upsert.apply.return_value = UpdateResult(added=[(1,)], rejected=[((2,), "why")])
    session = create_autospec(Session, instance=True)
    records = [{"number": 1}]

    result = Updater(consolidator, upsert).run(session, records)

    consolidator.consolidate.assert_called_once_with(records)
    upsert.apply.assert_called_once_with(session, merged)
    assert result == UpdateResult(
        added=[(1,)],
        rejected=[
            ({"name": "x"}, "no usable key"),
            ({"name": "y"}, "no usable key"),
            ((2,), "why"),
        ],
    )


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
    # Add combines within a run; across runs the newer total replaces the stored one
    assert result == UpdateResult(changes=[((1,), "visits", 2, 3)])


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
