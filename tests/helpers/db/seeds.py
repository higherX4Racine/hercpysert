## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Store the rows that other test rows' foreign keys need."""

from typing import Any

from sqlalchemy.orm import Session

from .models import Member


def add_member(session: Session, number: int = 1, **fields: Any) -> int:
    r"""Store a Member, with a placeholder name unless given, and return its id."""
    member = Member(number=number, **{"name": f"Member {number}", **fields})
    session.add(member)
    session.flush()
    return member.id
