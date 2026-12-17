## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Test models, a database of them, and helpers for using it.

The database is a test fixture, not a subject: these helpers let tests check
what hercpysert reads and writes without testing SQLAlchemy or the database.

Tests use an in-memory SQLite database unless the environment variable
``TEST_DB_URL`` names a server database, in which case ``sqlheavy`` supplies
the fixtures.
"""

import os

from .models import Award, Base, Coach, Enrollment, Label, Member, Person, Rating, Tag
from .rows import StatementLog, assert_stored, count_rows, keyed, stored
from .seeds import add_member

if os.environ.get("TEST_DB_URL"):
    from .sqlheavy import db_engine, db_session
else:
    from .sqlite import db_engine, db_session

__all__ = [
    "Award",
    "Base",
    "Coach",
    "Enrollment",
    "Label",
    "Member",
    "Person",
    "Rating",
    "StatementLog",
    "Tag",
    "add_member",
    "assert_stored",
    "count_rows",
    "db_engine",
    "db_session",
    "keyed",
    "stored",
]
