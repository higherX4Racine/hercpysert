## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.field_settings; no database needed."""

from typing import Any

import pytest

from hercpysert import (
    Add,
    CaseInsensitive,
    Catalog,
    Exact,
    FieldSettings,
    Greatest,
    LogicalOr,
    Overwrite,
    Rounded,
    field_settings_from_dict,
)

DEFAULT = FieldSettings()


def test_defaults() -> None:
    assert DEFAULT.combiner == Overwrite()
    assert DEFAULT.comparer == Exact()


def test_settings_are_immutable_and_hashable() -> None:
    settings = FieldSettings(Add(), Rounded(2))
    assert hash(settings) == hash(FieldSettings(Add(), Rounded(2)))
    with pytest.raises(AttributeError):
        settings.combiner = Overwrite()  # type: ignore[misc]


# ---- from plain data -----------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({}, DEFAULT),
        ({"combiner": "Greatest"}, FieldSettings(combiner=Greatest())),
        (
            {"comparer": {"name": "Rounded", "places": 2}},
            FieldSettings(comparer=Rounded(places=2)),
        ),
        (
            {"combiner": "LogicalOr", "comparer": "CaseInsensitive"},
            FieldSettings(LogicalOr(), CaseInsensitive()),
        ),
    ],
)
def test_from_dict(entry: Any, expected: FieldSettings) -> None:
    assert FieldSettings.from_dict(entry) == expected


def test_from_dict_uses_the_catalogs_given() -> None:
    combiners = Catalog("combiner")
    combiners.register(Add, name="Sum")
    assert FieldSettings.from_dict({"combiner": "Sum"}, combiners=combiners) == FieldSettings(
        Add()
    )
    with pytest.raises(ValueError, match="no combiner named 'Add'"):
        FieldSettings.from_dict({"combiner": "Add"}, combiners=combiners)


def test_from_dict_refuses_unknown_keys() -> None:
    with pytest.raises(ValueError, match=r"unknown field settings keys \['combine'\]"):
        FieldSettings.from_dict({"combine": "Add"})


def test_from_dict_refuses_a_non_mapping() -> None:
    with pytest.raises(TypeError, match="must be a mapping, not str"):
        FieldSettings.from_dict("Add")  # type: ignore[arg-type]


def test_from_dict_notes_which_part_is_wrong() -> None:
    with pytest.raises(ValueError, match="no comparer named 'Exactly'") as caught:
        FieldSettings.from_dict({"combiner": "Add", "comparer": "Exactly"})
    assert caught.value.__notes__ == ["in comparer"]


def test_field_settings_from_dict() -> None:
    entries = {"visits": {"combiner": "Add"}, "name": {"comparer": "CaseInsensitive"}}
    assert field_settings_from_dict(entries) == {
        "visits": FieldSettings(Add()),
        "name": FieldSettings(comparer=CaseInsensitive()),
    }


def test_field_settings_from_dict_notes_the_field() -> None:
    with pytest.raises(TypeError, match="places") as caught:
        field_settings_from_dict({"score": {"comparer": {"name": "Exact", "places": 2}}})
    assert caught.value.__notes__ == ["in comparer", "in field_settings.score"]
