## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.key_table.Batching."""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from hercpysert import Batching


@pytest.mark.parametrize(
    ("batching", "width", "expected"),
    [
        (Batching(1000), 1, 500),
        (Batching(1000), 3, 250),
        (Batching(1000, max_keys=100), 1, 100),
        (Batching(1000, max_keys=900), 1, 500),
        (Batching(3), 5, 1),
    ],
    ids=["two-each", "four-each", "key-limit", "parameter-limit", "at-least-one"],
)
def test_keys_per_query(batching: Batching, width: int, expected: int) -> None:
    assert batching.keys_per_query(width) == expected


@pytest.mark.parametrize(
    ("max_parameters", "max_keys"),
    [(0, None), (-1, None), (10, 0)],
    ids=["zero", "negative", "keys"],
)
def test_limits_must_be_at_least_one(max_parameters: int, max_keys: int | None) -> None:
    with pytest.raises(ValueError, match="must be at least 1"):
        Batching(max_parameters, max_keys)


def test_from_database_reads_sqlites_limits(db_session: Session) -> None:
    if db_session.get_bind().dialect.name != "sqlite":
        pytest.skip("only SQLite reports its limits")
    driver_connection = db_session.connection().connection.dbapi_connection
    assert isinstance(driver_connection, sqlite3.Connection)
    driver_connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 77)
    driver_connection.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 11)
    assert Batching.from_database(db_session) == Batching(max_parameters=77, max_keys=11)


def test_from_database_refuses_other_databases() -> None:
    session = MagicMock(spec=Session)
    session.connection.return_value.dialect.name = "postgresql"
    with pytest.raises(ValueError, match="can't read query limits from a postgresql database"):
        Batching.from_database(session)


def test_resolve_prefers_the_given_batching() -> None:
    given = Batching(10)
    assert Batching.resolve(given, MagicMock(spec=Session)) is given


def test_resolve_reads_the_database_otherwise(db_session: Session) -> None:
    if db_session.get_bind().dialect.name != "sqlite":
        pytest.skip("only SQLite reports its limits")
    assert Batching.resolve(None, db_session) == Batching.from_database(db_session)
