## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Build Upsert input and read back what hercpysert wrote to the database.

Records are keyed the way hercpysert keys them: by the model's unique fields,
or by its primary key if it has no other uniqueness constraint.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import TracebackType
from typing import Any

from sqlalchemy import Connection, Engine, event, select
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy.sql.functions import count

from hercpysert import Inspector, Key, Record


def keyed(model: type[DeclarativeBase], records: Iterable[Record]) -> dict[Key, Record]:
    r"""``records`` keyed like a Consolidator's output, for feeding an Upsert.

    Missing key fields become ``None``. Later records replace earlier ones
    with the same key.
    """
    key_fields = Inspector(model).key_fields
    return {tuple(r.get(f) for f in key_fields): dict(r) for r in records}


def stored(session: Session, model: type[DeclarativeBase]) -> dict[Key, Record]:
    r"""Every stored row of ``model``: key and unconstrained fields, by key.

    Rows with the same key collapse into one entry; use ``count_rows`` to see
    duplicates.
    """
    inspector = Inspector(model)
    names = dict.fromkeys((*inspector.key_fields, *inspector.unconstrained_fields))
    rows = session.execute(select(*(getattr(model, n) for n in names)))
    return {
        tuple(row[f] for f in inspector.key_fields): row
        for row in (r._asdict() for r in rows)
    }


def count_rows(session: Session, model: type[DeclarativeBase]) -> int:
    r"""How many rows of ``model`` are stored."""
    return session.scalar(select(count()).select_from(model)) or 0


def assert_stored(
    session: Session, model: type[DeclarativeBase], expected: Mapping[Key, Record]
) -> None:
    r"""The stored keys are exactly ``expected``'s, with at least its values."""
    actual = stored(session, model)
    assert set(actual) == set(expected)
    for key, fields in expected.items():
        assert {f: actual[key][f] for f in fields} == dict(fields), key


class StatementLog:
    r"""Record the SQL statements a session sends while the context is open.

    Examples
    --------
    >>> with StatementLog(session) as log:
    ...     upsert.apply(session, records)
    >>> len(log.selects)
    """

    def __init__(self, session: Session) -> None:
        self._bind: Engine | Connection = session.get_bind()
        self.statements: list[str] = []

    @property
    def selects(self) -> list[str]:
        r"""The recorded statements that are SELECTs."""
        return [s for s in self.statements if s.lstrip().upper().startswith("SELECT")]

    def _record(self, _conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        self.statements.append(statement)

    def __enter__(self) -> StatementLog:
        event.listen(self._bind, "before_cursor_execute", self._record)
        return self

    def __exit__(
        self,
        _type: type[BaseException] | None,
        _value: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None:
        event.remove(self._bind, "before_cursor_execute", self._record)
