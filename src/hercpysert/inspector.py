## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Introspect an ORM model's key and target fields."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Column, ColumnElement, Table, UniqueConstraint, inspect
from sqlalchemy.orm import DeclarativeBase, Mapper
from sqlalchemy.orm.exc import UnmappedColumnError

from .typedefs import FieldNames


@dataclass
class Inspector:
    r"""Work out a model's primary key, unique constraint and target fields.

    Each table may have at most one unique constraint besides its primary key;
    the constraint may span several fields.

    Attributes
    ----------
    model: type[DeclarativeBase]
        The ORM-mapped class being inspected
    primary_keys: FieldNames
        The name(s) of a model's primary key column(s).
    unique_fields: FieldNames | None
        The names of any fields that participate in a model's uniqueness constraint.
    nullable_unique_fields: FieldNames
        Unique fields whose columns allow NULL; if a NULL is there then it is a key value.
    key_fields: FieldNames
        The fields that identify a record:
        unique_fields if the model has a uniqueness constraint, otherwise primary_keys.
    discriminator: str | None
        The field that records a polymorphic model's subclass, if it has one.
    unconstrained_fields: FieldNames
        Fields that are neither primary keys nor in the uniqueness constraint
    required_fields: FieldNames
        Unconstrained fields a new row must supply: NOT NULL with no default.

    """

    model: type[DeclarativeBase]
    primary_keys: FieldNames = field(init=False)
    unique_fields: FieldNames | None = field(init=False)
    nullable_unique_fields: FieldNames = field(init=False)
    key_fields: FieldNames = field(init=False)
    discriminator: str | None = field(init=False)
    unconstrained_fields: FieldNames = field(init=False)
    required_fields: FieldNames = field(init=False)

    def __post_init__(self):
        self._mapper: Mapper[DeclarativeBase] = inspect(self.model)
        self.primary_keys = self.find_primary_keys()
        self.unique_fields = self.find_unique_fields()
        self.nullable_unique_fields = self.find_nullable_unique_fields()
        self.key_fields = self.unique_fields or self.primary_keys
        self.discriminator = self.find_discriminator()
        self.unconstrained_fields = self.find_unconstrained_fields()
        self.required_fields = self.find_required_fields()

    def _prop_key(self, column: ColumnElement[Any]) -> str | None:
        try:
            return self._mapper.get_property_by_column(column).key
        except UnmappedColumnError:
            return None

    def _prop_keys(self, columns: Iterable[ColumnElement[Any]]) -> list[str]:
        return [k for k in [self._prop_key(c) for c in columns] if k is not None]

    def find_primary_keys(self) -> FieldNames:
        r"""Find the name(s) of a model's primary key column(s)"""
        # dict.fromkeys dedupes: joined inheritance maps person.id and student.id to one "id"
        return tuple(dict.fromkeys(self._prop_keys(self._mapper.primary_key)))

    def find_unique_fields(self) -> FieldNames | None:
        r"""Identify fields that participate in a model's uniqueness constraint."""
        pk = set(self.primary_keys)
        found: list[FieldNames] = []
        for table in self._mapper.tables:
            if not isinstance(table, Table):
                continue
            groups = [
                c.columns for c in table.constraints if isinstance(c, UniqueConstraint)
            ]
            groups += [ix.columns for ix in table.indexes if ix.unique]
            for cols in groups:
                names = tuple(self._prop_keys(cols))
                if (
                    not names
                    or len(names) != len(cols)
                    or set(names) <= pk
                    or names in found
                ):
                    continue
                found.append(names)
        if len(found) > 1:
            raise ValueError(
                f"{self.model.__name__} has {len(found)} unique constraints {found}; "
                "each table may have at most one besides the primary key"
            )
        return found[0] if found else None

    def find_nullable_unique_fields(self) -> FieldNames:
        r"""Unique fields whose columns allow NULL."""
        return tuple(
            f
            for f in self.unique_fields or ()
            if self._mapper.column_attrs[f].columns[0].nullable
        )

    def find_discriminator(self) -> str | None:
        r"""The field that records a polymorphic model's subclass, if any."""
        if self._mapper.polymorphic_on is None:
            return None
        return self._prop_key(self._mapper.polymorphic_on)

    def find_unconstrained_fields(self) -> FieldNames:
        r"""Other fields that are neither unique nor primary keys"""
        skip = {*self.primary_keys, *(self.unique_fields or ()), self.discriminator}
        return tuple(
            prop.key
            for prop in self._mapper.column_attrs
            if prop.key not in skip and isinstance(prop.columns[0], Column)
        )

    def find_required_fields(self) -> FieldNames:
        r"""Unconstrained fields that are NOT NULL and have no default."""
        required: list[str] = []
        for f in self.unconstrained_fields:
            col = self._mapper.column_attrs[f].columns[0]
            if (
                isinstance(col, Column)
                and not col.nullable
                and col.default is None
                and col.server_default is None
            ):
                required.append(f)
        return tuple(required)

    def python_type(self, name: str) -> type | None:
        r"""The Python type of a field's column, or None if its type doesn't say.

        SQLAlchemy reports ``object`` for column types such as ``JSON`` and
        ``PickleType`` whose values could be anything; that says nothing, so
        it becomes None.
        """
        python_type = self._mapper.column_attrs[name].columns[0].type.python_type
        return None if python_type is object else python_type
