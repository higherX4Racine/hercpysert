## Copyright (C) 2026 by Higher Expectations for Racine County
r"""A fresh in-memory SQLite database of the test models for every test."""

from collections.abc import Generator
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from .models import Base


@pytest.fixture
def db_engine() -> Generator[Engine, None, None]:
    r"""An in-memory SQLite engine with every test model's table created.

    ``StaticPool`` keeps the one connection open, so the database lives as long
    as the engine. Foreign keys are enforced, which SQLite does not do unless
    asked.
    """
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enforce_foreign_keys(connection: Any, _record: Any) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    r"""A session on the test's own database; nothing is committed for you."""
    with Session(db_engine) as session:
        yield session
