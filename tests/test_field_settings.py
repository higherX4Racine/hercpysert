## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.field_settings; no database needed."""

from typing import Any

import pytest
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from hercpysert import (
    Add,
    CaseInsensitive,
    Exact,
    FieldSettings,
    Inspector,
    LogicalOr,
    Overwrite,
    Rounded,
    UtcNaive,
)
from hercpysert.field_settings import resolve_field_settings

from .helpers.db import Coach, Enrollment, Member, Rating

DEFAULT = FieldSettings()


class Opaque(UserDefinedType[Any]):  # pylint: disable=abstract-method
    r"""A column type that doesn't say which Python type it holds."""

    cache_ok = True

    def get_col_spec(self, **_: Any) -> str:
        return "OPAQUE"


class ProbeBase(DeclarativeBase):
    r"""Its own MetaData keeps this table out of the test database."""

    metadata = MetaData()


class ProbeOpaque(ProbeBase):
    r"""Has a column whose type reports no Python type."""

    __tablename__ = "probe_opaque"

    id: Mapped[int] = mapped_column(primary_key=True)
    blob: Mapped[Any] = mapped_column(Opaque())


def resolve(model: type[DeclarativeBase], given: Any) -> dict[str, FieldSettings]:
    return resolve_field_settings(Inspector(model), given)


def test_defaults() -> None:
    assert DEFAULT.combiner == Overwrite()
    assert DEFAULT.comparer == Exact()


def test_settings_are_immutable_and_hashable() -> None:
    settings = FieldSettings(Add(), Rounded(2))
    assert hash(settings) == hash(FieldSettings(Add(), Rounded(2)))
    with pytest.raises(AttributeError):
        settings.combiner = Overwrite()  # type: ignore[misc]


@pytest.mark.parametrize("given", [None, {}], ids=["none", "empty"])
def test_every_field_gets_the_default(given: Any) -> None:
    resolved = resolve(Member, given)
    assert list(resolved) == ["number", "name", "nickname", "visits", "active"]
    assert set(resolved.values()) == {DEFAULT}


def test_given_settings_replace_defaults() -> None:
    visits = FieldSettings(combiner=Add())
    resolved = resolve(Member, {"visits": visits, "number": FieldSettings(comparer=Exact())})
    assert resolved["visits"] is visits
    assert resolved["name"] == DEFAULT


def test_key_fields_come_first() -> None:
    assert list(resolve(Enrollment, None)) == ["member_id", "start", "end", "note"]


def test_inherited_fields_are_included() -> None:
    assert list(resolve(Coach, None)) == ["badge", "family_name", "given_name", "certified"]


def test_composite_primary_key_fields_can_have_settings() -> None:
    resolved = resolve(Rating, {"tag_id": FieldSettings(comparer=Rounded(0))})
    assert resolved["tag_id"].comparer == Rounded(0)


def test_key_field_may_name_overwrite_explicitly() -> None:
    settings = FieldSettings(Overwrite(), CaseInsensitive())
    assert resolve(Coach, {"badge": settings})["badge"] is settings


def test_input_is_not_mutated() -> None:
    given = {"visits": FieldSettings(Add())}
    resolve(Member, given)
    assert given == {"visits": FieldSettings(Add())}


@pytest.mark.parametrize(
    "value",
    [Add(), "Add", None, {"combiner": Add()}],
    ids=["bare-combiner", "string", "none", "dict"],
)
def test_values_must_be_field_settings(value: Any) -> None:
    with pytest.raises(TypeError, match=r"Member\.visits must be a FieldSettings"):
        resolve(Member, {"visits": value})


REFUSED_CASES: list[tuple[str, type[DeclarativeBase], str, FieldSettings, str]] = [
    # (id, model, field, settings, message pattern)
    ("typo", Member, "nickame", DEFAULT, r"Member\.nickame is not a field"),
    ("class-attribute", Member, "__tablename__", DEFAULT, r"is not a field"),
    ("discriminator", Coach, "type", DEFAULT, r"Coach\.type is the polymorphic discriminator"),
    ("surrogate-key", Member, "id", DEFAULT, r"Member\.id is a primary key but not the key"),
    ("inherited-key", Coach, "id", DEFAULT, r"Coach\.id is a primary key but not the key"),
    (
        "combiner-on-key",
        Member,
        "number",
        FieldSettings(combiner=Add()),
        r"Member\.number is a key field, so it can't have a combiner",
    ),
    (
        "combiner-on-nullable-key",
        Enrollment,
        "end",
        FieldSettings(combiner=LogicalOr()),
        r"Enrollment\.end is a key field",
    ),
    (
        "text-comparer-on-int",
        Member,
        "visits",
        FieldSettings(comparer=CaseInsensitive()),
        r"CaseInsensitive can't compare Member\.visits: it accepts \['str'\], "
        r"but the column holds int",
    ),
    (
        "number-comparer-on-text",
        Member,
        "name",
        FieldSettings(comparer=Rounded()),
        r"Rounded can't compare Member\.name",
    ),
    (
        "datetime-comparer-on-date",
        Enrollment,
        "start",
        FieldSettings(comparer=UtcNaive()),
        r"UtcNaive can't compare Enrollment\.start: .* holds date",
    ),
]


@pytest.mark.parametrize(
    ("model", "field", "settings", "message"),
    [case[1:] for case in REFUSED_CASES],
    ids=[case[0] for case in REFUSED_CASES],
)
def test_refused_settings(
    model: type[DeclarativeBase], field: str, settings: FieldSettings, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        resolve(model, {field: settings})


@pytest.mark.parametrize(
    ("field", "comparer"),
    [("visits", Rounded()), ("active", Rounded(0)), ("nickname", CaseInsensitive())],
    ids=["int-column", "bool-is-an-int", "nullable-text"],
)
def test_accepted_comparer_types(field: str, comparer: Any) -> None:
    assert resolve(Member, {field: FieldSettings(comparer=comparer)})[field].comparer == comparer


def test_plain_functions_skip_the_type_check() -> None:
    def first_letter(value: Any) -> Any:
        return None if value is None else str(value)[:1]

    resolved = resolve(Member, {"visits": FieldSettings(Add(), first_letter)})
    assert resolved["visits"].comparer is first_letter


def test_columns_without_a_python_type_skip_the_type_check() -> None:
    assert Inspector(ProbeOpaque).python_type("blob") is None
    resolved = resolve(ProbeOpaque, {"blob": FieldSettings(comparer=CaseInsensitive())})
    assert resolved["blob"].comparer == CaseInsensitive()
