## Copyright (C) 2026 by Higher Expectations for Racine County
r"""A placeholder backend for server databases such as PostgreSQL.

Set ``TEST_DB_URL`` to a SQLAlchemy URL for an empty, disposable database to
use these fixtures instead of the in-memory SQLite ones. The tables are
created once per test run and dropped at the end; each test runs inside a
transaction that is rolled back afterwards.

Nothing in the suite runs against a server database yet. Each major database
will eventually get its own suite, because hercpysert's field settings depend
on the database they are written for.
"""

import os
from collections.abc import Generator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from .models import Base


@pytest.fixture(scope="session")
def db_engine() -> Generator[Engine, None, None]:
    r"""One engine for the whole run; creating a server database per test is slow."""
    db_url = os.getenv("TEST_DB_URL")
    if not db_url:
        raise ValueError("Set TEST_DB_URL to use a server test database")

    engine = create_engine(db_url)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    r"""A session inside a transaction that is rolled back after the test.

    Commits by the code under test become SAVEPOINT releases, so nothing
    reaches the database permanently.
    """
    connection = db_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()
