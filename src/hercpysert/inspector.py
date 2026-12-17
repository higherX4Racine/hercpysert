## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Introspect an ORM model's key and target fields."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Any

from sqlalchemy import Column, ColumnElement, ForeignKeyConstraint, Table, UniqueConstraint, inspect
from sqlalchemy.orm import DeclarativeBase, Mapper
from sqlalchemy.types import TypeEngine
from sqlalchemy.orm.exc import UnmappedColumnError

from .typedefs import FieldNames, Key


@dataclass(frozen=True)
class Reference:
    r"""One foreign key of a model: the fields that hold it and what it points at.

    Attributes
    ----------
    fields: FieldNames
        The model's fields that make up the foreign key, in the constraint's order.
    columns: tuple[Column, ...]
        The stored columns the fields point at, in the same order.
    target: str
        The name of the model that owns ``columns``, or their table's name if
        no model maps it; used in messages.
    target_fields: FieldNames
        The names of ``columns`` in ``target``; used in messages.
    target_model: type[Any] | None
        The model whose table holds ``columns``, or None if no model maps it.
    """

    fields: FieldNames
    columns: tuple[Column[Any], ...]
    target: str
    target_fields: FieldNames
    target_model: type[Any] | None = None

    def describe_missing(self, values: Key) -> str:
        r"""Say that no stored row has ``values``, such as ``no Member with id 7``."""
        if len(values) == 1:
            return f"no {self.target} with {self.target_fields[0]} {values[0]!r}"
        return f"no {self.target} with ({', '.join(self.target_fields)}) {values!r}"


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
    key_fields: FieldNames
        The fields that identify a record: those of the model's uniqueness
        constraint if it has one, otherwise its primary key(s).
    nullable_key_fields: frozenset[str]
        Key fields whose columns allow NULL; a NULL there is a key value.
        Only fields of a uniqueness constraint can be nullable.
    unconstrained_fields: FieldNames
        Fields that are neither primary keys nor key fields, nor the
        polymorphic discriminator.
    required_fields: FieldNames
        Unconstrained fields a new row must supply: NOT NULL with no default.

    """

    model: type[DeclarativeBase]
    primary_keys: FieldNames = field(init=False)
    key_fields: FieldNames = field(init=False)
    nullable_key_fields: frozenset[str] = field(init=False)
    unconstrained_fields: FieldNames = field(init=False)
    required_fields: FieldNames = field(init=False)

    def __post_init__(self):
        self._mapper: Mapper[DeclarativeBase] = inspect(self.model)
        self.primary_keys = self.find_primary_keys()
        self.key_fields = self.find_unique_fields() or self.primary_keys
        self.nullable_key_fields = self.find_nullable_key_fields()
        self.unconstrained_fields = self.find_unconstrained_fields()
        self.required_fields = self.find_required_fields()

    @property
    def discriminator(self) -> str | None:
        r"""The field that records a polymorphic model's subclass, if it has one."""
        if self._mapper.polymorphic_on is None:
            return None
        return self._prop_key(self._mapper.polymorphic_on)

    @property
    def carried_keys(self) -> FieldNames:
        r"""Primary keys that aren't key fields.

        Records may supply them: a new row keeps the supplied value, and a
        stored row's value never changes.
        """
        return tuple(p for p in self.primary_keys if p not in self.key_fields)

    @property
    def writable_fields(self) -> FieldNames:
        r"""The fields records can fill: primary keys, key fields and unconstrained fields.

        The polymorphic discriminator isn't one: the ORM sets it from the
        model's class.
        """
        fields = (*self.primary_keys, *self.key_fields, *self.unconstrained_fields)
        return tuple(dict.fromkeys(fields))

    def check_fields(self, names: Iterable[str]) -> None:
        r"""Raise if any of ``names`` isn't a field records can fill.

        Use it to catch a misspelled field before any record is read: fields
        that the model doesn't have are otherwise ignored when records are
        consolidated. Each wrong name is listed with why it can't be filled,
        or with the writable fields it is closest to.

        Raises
        ------
        ValueError
            If a name isn't one of :attr:`writable_fields`.
        """
        writable = self.writable_fields
        problems = [self._describe_unwritable(n, writable) for n in names if n not in writable]
        if problems:
            raise ValueError(f"records can't fill {', '.join(problems)}")

    def _describe_unwritable(self, name: str, writable: FieldNames) -> str:
        r"""``Model.name`` with why records can't fill it, or what it may have meant."""
        dotted = f"{self.model.__name__}.{name}"
        if name == self.discriminator:
            return f"{dotted} (the polymorphic discriminator, which the ORM sets)"
        if close := get_close_matches(name, writable, n=3):
            return f"{dotted} (did you mean {' or '.join(close)}?)"
        return dotted

    @property
    def references(self) -> tuple[Reference, ...]:
        r"""The model's foreign keys; see :meth:`find_references`."""
        return self.find_references()

    @property
    def primary_key_columns(self) -> tuple[ColumnElement[Any], ...]:
        r"""The columns of the model's primary key, in ``primary_keys`` order.

        In joined inheritance they are the root table's columns, which every
        subclass shares, so they show whether any row of the hierarchy holds
        a given key.
        """
        return tuple(self._mapper.primary_key)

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
        r"""The fields of the model's uniqueness constraint, if it has one.

        Needs ``primary_keys``.
        """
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

    def find_nullable_key_fields(self) -> frozenset[str]:
        r"""Key fields whose columns allow NULL; needs ``key_fields``."""
        nullable: set[str] = set()
        for f in self.key_fields:
            col = self._mapper.column_attrs[f].columns[0]
            if isinstance(col, Column) and col.nullable:
                nullable.add(f)
        return frozenset(nullable)

    def find_unconstrained_fields(self) -> FieldNames:
        r"""Fields that aren't primary keys, key fields or the discriminator.

        Needs ``primary_keys`` and ``key_fields``.
        """
        skip = {*self.primary_keys, *self.key_fields, self.discriminator}
        return tuple(
            prop.key
            for prop in self._mapper.column_attrs
            if prop.key not in skip and isinstance(prop.columns[0], Column)
        )

    def find_required_fields(self) -> FieldNames:
        r"""Unconstrained fields that are NOT NULL and have no default.

        Needs ``unconstrained_fields``.
        """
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

    def find_references(self) -> tuple[Reference, ...]:
        r"""The model's foreign keys whose columns are all mapped to fields.

        A foreign key made of primary key columns that points into one of the
        model's own tables is skipped: it is how joined inheritance links a
        child row to its parent row, which is written along with it. A
        self-reference on other columns, such as a ``manager_id``, is kept.
        The references are sorted by their fields.
        """
        owners = {m.local_table: m for m in self._mapper.registry.mappers}
        found: list[Reference] = []
        for table in self._mapper.tables:
            if not isinstance(table, Table):
                continue
            for constraint in table.foreign_key_constraints:
                reference = self._reference(constraint, owners)
                if reference is not None:
                    found.append(reference)
        return tuple(sorted(found, key=lambda r: r.fields))

    def _reference(
        self, constraint: ForeignKeyConstraint, owners: dict[Any, Mapper[Any]]
    ) -> Reference | None:
        local = [element.parent for element in constraint.elements]
        targets = tuple(element.column for element in constraint.elements)
        fields = tuple(self._prop_keys(local))
        if len(fields) != len(local):
            return None
        target_table = targets[0].table
        if all(c.primary_key for c in local) and target_table in self._mapper.tables:
            return None
        owner = owners.get(target_table)
        if owner is None:
            return Reference(fields, targets, target_table.name, tuple(c.name for c in targets))
        names = []
        for column in targets:
            try:
                names.append(owner.get_property_by_column(column).key)
            except UnmappedColumnError:
                names.append(column.name)
        return Reference(fields, targets, owner.class_.__name__, tuple(names), owner.class_)

    def column_type(self, name: str) -> TypeEngine[Any]:
        r"""The SQL type of a field's column, for binding values the way the column does."""
        return self._mapper.column_attrs[name].columns[0].type

    def python_type(self, name: str) -> type | None:
        r"""The Python type of a field's column, or None if its type doesn't say.

        SQLAlchemy reports ``object`` for column types such as ``JSON`` and
        ``PickleType`` whose values could be anything; that says nothing, so
        it becomes None.
        """
        python_type = self.column_type(name).python_type
        return None if python_type is object else python_type
