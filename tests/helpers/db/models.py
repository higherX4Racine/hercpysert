## Copyright (C) 2026 by Higher Expectations for Racine County
r"""A small club schema whose tables cover the key layouts hercpysert handles.

Declaring these classes connects to nothing, so Inspector and Consolidator
tests can use them without a database. The ``db_engine`` fixture creates their
tables in an in-memory SQLite database for Upsert and Updater tests.

========== ============================== =====================================
Model      Key fields                     Also covers
========== ============================== =====================================
Tag        ``id`` (primary key only)      no unique constraint at all
Label      ``code`` (one column)          a key that SQLite compares without case
Member     ``number`` (one column)        required, defaulted, server-defaulted
                                          and nullable fields
Enrollment ``member_id, start, end``      a nullable key field and a foreign key
Rating     ``member_id, tag_id``          a composite primary key
Person     ``id`` (primary key only)      the root of joined inheritance
Coach      ``badge`` (one column)         a joined-inheritance child, with
                                          required fields in both tables
Award      ``name`` (one column)          a two-column foreign key, a foreign
                                          key to a case-insensitive column,
                                          and a reference to its own table
========== ============================== =====================================
"""

# pylint: disable=too-few-public-methods  # ORM models are data, not behavior

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    ForeignKey,
    ForeignKeyConstraint,
    MetaData,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    r"""The declarative base for every test model."""

    metadata = MetaData()


class Tag(Base):
    r"""Keyed only by its primary key, which the records supply."""

    __tablename__ = "tag"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    label: Mapped[str | None] = mapped_column(String(40))


class Label(Base):
    r"""Keyed by ``code``, which SQLite compares case-insensitively.

    Other databases get a plain string column, whose collation is theirs.
    """

    __tablename__ = "label"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(
        String(20).with_variant(String(20, collation="NOCASE"), "sqlite"), unique=True
    )
    title: Mapped[str | None] = mapped_column(String(80))


class Member(Base):
    r"""Keyed by one unique column; a new row must supply ``name``."""

    __tablename__ = "member"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(80))
    nickname: Mapped[str | None] = mapped_column(String(40))
    visits: Mapped[int] = mapped_column(default=0)
    active: Mapped[bool] = mapped_column(server_default=text("1"))


class Enrollment(Base):
    r"""Keyed by three columns; ``end`` is NULL while an enrollment is open."""

    __tablename__ = "enrollment"
    __table_args__ = (UniqueConstraint("member_id", "start", "end"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("member.id"))
    start: Mapped[date]
    end: Mapped[date | None]
    note: Mapped[str | None] = mapped_column(String(200))


class Rating(Base):
    r"""Keyed by a two-column primary key and no other constraint."""

    __tablename__ = "rating"

    member_id: Mapped[int] = mapped_column(ForeignKey("member.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"), primary_key=True)
    score: Mapped[int]


class Person(Base):
    r"""The parent table of a joined-inheritance hierarchy."""

    __tablename__ = "person"

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(20))
    family_name: Mapped[str] = mapped_column(String(80))
    given_name: Mapped[str | None] = mapped_column(String(80))

    __mapper_args__ = {"polymorphic_on": "type", "polymorphic_identity": "person"}


class Coach(Person):
    r"""A child table whose unique ``badge`` identifies the whole record."""

    __tablename__ = "coach"

    id: Mapped[int] = mapped_column(ForeignKey("person.id"), primary_key=True)
    badge: Mapped[str] = mapped_column(String(20), unique=True)
    certified: Mapped[bool]

    __mapper_args__ = {"polymorphic_identity": "coach"}


class Award(Base):
    r"""Keyed by ``name``; every other field refers to a stored row.

    ``member_id`` and ``tag_id`` together point at a Rating, ``label_code``
    at a Label's case-insensitive code, and ``previous_id`` at another Award.
    """

    __tablename__ = "award"
    __table_args__ = (
        ForeignKeyConstraint(["member_id", "tag_id"], ["rating.member_id", "rating.tag_id"]),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)
    member_id: Mapped[int | None]
    tag_id: Mapped[int | None]
    label_code: Mapped[str | None] = mapped_column(String(20), ForeignKey("label.code"))
    previous_id: Mapped[int | None] = mapped_column(ForeignKey("award.id"))
