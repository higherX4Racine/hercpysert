## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.inspector.Inspector; no database needed."""

from __future__ import annotations

from typing import Any, NamedTuple, cast

import pytest
from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    case,
    column,
    func,
    literal_column,
    table,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, registry

from hercpysert import FieldNames, Inspector, Reference

from .helpers.db import Award, Coach, Enrollment, Label, Member, Person, Rating, Tag


class InspectorFields(NamedTuple):
    r"""Inspector's attributes and its discriminator property."""

    primary_keys: FieldNames
    key_fields: FieldNames
    nullable_key_fields: frozenset[str]
    discriminator: str | None
    unconstrained_fields: FieldNames
    required_fields: FieldNames


# ---- test-only models for mappings the shared test schema doesn't use -----------


class ProbeBase(DeclarativeBase):
    r"""Its own MetaData keeps these tables out of the test database."""

    metadata = MetaData()


class ProbeSkippedConstraints(ProbeBase):
    r"""One real unique constraint among several that Inspector must skip."""

    __table__ = Table(
        "probe_skipped_constraints",
        ProbeBase.metadata,
        Column("id", Integer, primary_key=True),
        Column("code", String, nullable=False),
        Column("name", String, nullable=False),
        Column("hidden", String),
        # the real one
        UniqueConstraint("code", name="uq_code"),
        # covers only the primary key
        UniqueConstraint("id", name="uq_id"),
        # repeats uq_code as an index
        Index("ix_code", "code", unique=True),
        # an expression, so no columns
        Index("ix_lower_name", func.lower(literal_column("name")), unique=True),
        # "hidden" isn't mapped, so the ORM can't match on this one
        UniqueConstraint("code", "hidden", name="uq_code_hidden"),
    )
    __mapper_args__ = {"exclude_properties": ["hidden"]}


class ProbeTwoUniqueConstraints(ProbeBase):
    r"""Breaks the at-most-one-unique-constraint rule."""

    __tablename__ = "probe_two_unique_constraints"

    id: Mapped[int] = mapped_column(primary_key=True)
    a: Mapped[str] = mapped_column(unique=True)
    b: Mapped[str] = mapped_column(unique=True)


class ProbeExpressionDiscriminator(ProbeBase):
    r"""polymorphic_on is an expression, which SQLAlchemy maps as a hidden property."""

    __tablename__ = "probe_expression_discriminator"
    __mapper_args__ = {
        "polymorphic_on": case((literal_column("kind") == "a", "a"), else_="other"),
        "polymorphic_identity": "other",
    }

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    name: Mapped[str]


class ProbeLightweight:
    r"""Mapped onto a lightweight TableClause, which is not a Table."""


_probe_light = table("probe_lightweight", column("id", Integer), column("value", String))
registry().map_imperatively(ProbeLightweight, _probe_light, primary_key=[_probe_light.c.id])


_probe_unmapped = Table(
    "probe_unmapped", ProbeBase.metadata, Column("code", String, primary_key=True)
)


class ProbeHidden(ProbeBase):
    r"""Its ``secret`` column isn't mapped to a field."""

    __table__ = Table(
        "probe_hidden",
        ProbeBase.metadata,
        Column("id", Integer, primary_key=True),
        Column("secret", Integer, unique=True),
    )
    __mapper_args__ = {"exclude_properties": ["secret"]}


class ProbeReferrer(ProbeBase):
    r"""Points at an unmapped table, at an unmapped column, and from an unmapped column."""

    __table__ = Table(
        "probe_referrer",
        ProbeBase.metadata,
        Column("id", Integer, primary_key=True),
        Column("code", String, ForeignKey("probe_unmapped.code")),
        Column("secret", Integer, ForeignKey("probe_hidden.secret")),
        Column("unseen_id", Integer, ForeignKey("probe_hidden.id")),
    )
    __mapper_args__ = {"exclude_properties": ["unseen_id"]}


CASES: list[tuple[str, Any, InspectorFields]] = [
    # (id, model, expected attributes)
    (
        "Tag-primary-key-only",
        Tag,
        InspectorFields(("id",), ("id",), frozenset(), None, ("label",), ()),
    ),
    (
        "Label",
        Label,
        InspectorFields(("id",), ("code",), frozenset(), None, ("title",), ()),
    ),
    # name is NOT NULL with no default; visits and active have defaults
    (
        "Member-required-and-defaults",
        Member,
        InspectorFields(
            ("id",),
            ("number",),
            frozenset(),
            None,
            ("name", "nickname", "visits", "active"),
            ("name",),
        ),
    ),
    (
        "Enrollment-nullable-key-field",
        Enrollment,
        InspectorFields(
            ("id",),
            ("member_id", "start", "end"),
            frozenset({"end"}),
            None,
            ("note",),
            (),
        ),
    ),
    (
        "Rating-composite-primary-key",
        Rating,
        InspectorFields(
            ("member_id", "tag_id"),
            ("member_id", "tag_id"),
            frozenset(),
            None,
            ("score",),
            ("score",),
        ),
    ),
    (
        "Person-inheritance-root",
        Person,
        InspectorFields(
            ("id",),
            ("id",),
            frozenset(),
            "type",
            ("family_name", "given_name"),
            ("family_name",),
        ),
    ),
    # person.id and coach.id collapse to one "id"
    (
        "Coach-inheritance-child",
        Coach,
        InspectorFields(
            ("id",),
            ("badge",),
            frozenset(),
            "type",
            ("family_name", "given_name", "certified"),
            ("family_name", "certified"),
        ),
    ),
    # Constraints on the primary key only, duplicates, expressions and
    # unmapped columns are skipped; the unmapped column isn't a field
    (
        "skipped-constraints",
        ProbeSkippedConstraints,
        InspectorFields(("id",), ("code",), frozenset(), None, ("name",), ("name",)),
    ),
    # The hidden property for an expression discriminator is excluded
    (
        "expression-discriminator",
        ProbeExpressionDiscriminator,
        InspectorFields(
            ("id",),
            ("id",),
            frozenset(),
            "_sa_polymorphic_on",
            ("kind", "name"),
            ("kind", "name"),
        ),
    ),
    # A TableClause has no constraints, and its columns aren't Column objects,
    # so nothing beyond the primary key is reported
    (
        "lightweight-table",
        cast(Any, ProbeLightweight),
        InspectorFields(("id",), ("id",), frozenset(), None, (), ()),
    ),
]


@pytest.mark.parametrize(
    ("model", "expected"), [row[1:] for row in CASES], ids=[row[0] for row in CASES]
)
def test_inspector(model: Any, expected: InspectorFields) -> None:
    inspector = Inspector(model)
    assert inspector.model is model
    assert InspectorFields(*(getattr(inspector, f) for f in InspectorFields._fields)) == expected


def test_more_than_one_unique_constraint_is_refused() -> None:
    with pytest.raises(ValueError, match="ProbeTwoUniqueConstraints has 2 unique constraints"):
        Inspector(ProbeTwoUniqueConstraints)


PYTHON_TYPE_CASES: list[tuple[Any, str, type | None]] = [
    (Member, "number", int),
    (Member, "name", str),
    (Member, "active", bool),
    (Coach, "family_name", str),
]


@pytest.mark.parametrize(
    ("model", "field", "expected"),
    PYTHON_TYPE_CASES,
    ids=[f"{m.__name__}.{f}" for m, f, _ in PYTHON_TYPE_CASES],
)
def test_python_type(model: Any, field: str, expected: type | None) -> None:
    assert Inspector(model).python_type(field) is expected


CARRIED_KEY_CASES: list[tuple[Any, tuple[str, ...]]] = [
    (Tag, ()),
    (Label, ("id",)),
    (Member, ("id",)),
    (Enrollment, ("id",)),
    (Rating, ()),
    (Person, ()),
    (Coach, ("id",)),
]


@pytest.mark.parametrize(
    ("model", "expected"), CARRIED_KEY_CASES, ids=[m.__name__ for m, _ in CARRIED_KEY_CASES]
)
def test_carried_keys_are_primary_keys_that_are_not_the_key(
    model: Any, expected: tuple[str, ...]
) -> None:
    assert Inspector(model).carried_keys == expected


PRIMARY_KEY_COLUMN_CASES: list[tuple[Any, list[str]]] = [
    (Member, ["member.id"]),
    (Rating, ["rating.member_id", "rating.tag_id"]),
    # joined inheritance: the root table's column, shared by every subclass
    (Coach, ["person.id"]),
]


@pytest.mark.parametrize(
    ("model", "expected"),
    PRIMARY_KEY_COLUMN_CASES,
    ids=[m.__name__ for m, _ in PRIMARY_KEY_COLUMN_CASES],
)
def test_primary_key_columns(model: Any, expected: list[str]) -> None:
    inspector = Inspector(model)
    columns = inspector.primary_key_columns
    assert [str(c) for c in columns] == expected
    assert len(columns) == len(inspector.primary_keys)


@pytest.mark.parametrize(
    ("model", "field", "expected"),
    [(Member, "number", Integer), (Label, "code", String), (Coach, "badge", String)],
    ids=["Member.number", "Label.code", "Coach.badge"],
)
def test_column_type(model: Any, field: str, expected: type) -> None:
    assert isinstance(Inspector(model).column_type(field), expected)


# ---- references ------------------------------------------------------------------


def described(model: Any) -> list[tuple[FieldNames, str, FieldNames, list[str]]]:
    r"""Each reference's fields, target, target fields and target columns' tables."""
    return [
        (r.fields, r.target, r.target_fields, [f"{c.table.name}.{c.name}" for c in r.columns])
        for r in Inspector(model).references
    ]


REFERENCE_CASES: list[tuple[str, Any, list[tuple[FieldNames, str, FieldNames, list[str]]]]] = [
    ("no-foreign-keys", Member, []),
    ("one", Enrollment, [(("member_id",), "Member", ("id",), ["member.id"])]),
    (
        "primary-keys-that-point-elsewhere",
        Rating,
        [
            (("member_id",), "Member", ("id",), ["member.id"]),
            (("tag_id",), "Tag", ("id",), ["tag.id"]),
        ],
    ),
    # coach.id -> person.id links the child row to its parent row
    ("inheritance-link-is-skipped", Coach, []),
    (
        "two-columns-and-self",
        Award,
        [
            (("label_code",), "Label", ("code",), ["label.code"]),
            (
                ("member_id", "tag_id"),
                "Rating",
                ("member_id", "tag_id"),
                ["rating.member_id", "rating.tag_id"],
            ),
            (("previous_id",), "Award", ("id",), ["award.id"]),
        ],
    ),
    # an unmapped table is named by its table name, an unmapped target column
    # by its column name, and a foreign key from an unmapped column is skipped
    (
        "unmapped-ends",
        ProbeReferrer,
        [
            (("code",), "probe_unmapped", ("code",), ["probe_unmapped.code"]),
            (("secret",), "ProbeHidden", ("secret",), ["probe_hidden.secret"]),
        ],
    ),
    ("lightweight-table", cast(Any, ProbeLightweight), []),
]


@pytest.mark.parametrize(
    ("model", "expected"),
    [row[1:] for row in REFERENCE_CASES],
    ids=[row[0] for row in REFERENCE_CASES],
)
def test_references(model: Any, expected: list[Any]) -> None:
    assert described(model) == expected


@pytest.mark.parametrize(
    ("index", "values", "message"),
    [
        (2, (7,), "no Award with id 7"),
        (0, ("abc",), "no Label with code 'abc'"),
        (1, (1, 2), "no Rating with (member_id, tag_id) (1, 2)"),
    ],
)
def test_describe_missing(index: int, values: tuple[Any, ...], message: str) -> None:
    reference: Reference = Inspector(Award).references[index]
    assert reference.describe_missing(values) == message


# ---- fields records can fill ------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        (Tag, ("id", "label")),
        (Member, ("id", "number", "name", "nickname", "visits", "active")),
        (Rating, ("member_id", "tag_id", "score")),
        # the discriminator "type" is left out
        (Coach, ("id", "badge", "family_name", "given_name", "certified")),
    ],
    ids=["Tag", "Member", "Rating-composite-primary-key", "Coach-discriminator"],
)
def test_writable_fields(model: Any, expected: FieldNames) -> None:
    assert Inspector(model).writable_fields == expected


def test_check_fields_accepts_writable_fields() -> None:
    Inspector(Coach).check_fields(["id", "badge", "certified"])
    Inspector(Coach).check_fields([])


@pytest.mark.parametrize(
    ("model", "names", "message"),
    [
        (Member, ["nickame"], r"^records can't fill Member\.nickame \(did you mean nickname"),
        (Member, ["zzz"], r"^records can't fill Member\.zzz$"),
        (
            Coach,
            ["type"],
            r"^records can't fill Coach\.type \(the polymorphic discriminator, "
            r"which the ORM sets\)$",
        ),
        (
            Member,
            ["name", "zzz", "nam3"],
            r"^records can't fill Member\.zzz, Member\.nam3 \(did you mean name",
        ),
    ],
    ids=["misspelled", "unknown", "discriminator", "several"],
)
def test_check_fields_refuses(model: Any, names: list[str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Inspector(model).check_fields(names)


def test_reference_target_model() -> None:
    by_fields = {r.fields: r.target_model for r in Inspector(ProbeReferrer).references}
    assert by_fields == {("code",): None, ("secret",): ProbeHidden}
    assert [r.target_model for r in Inspector(Rating).references] == [Member, Tag]
