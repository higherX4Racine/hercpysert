## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Unit tests for hercpysert.update_result."""

from dataclasses import fields

from hercpysert import UpdateResult


def test_defaults_are_empty() -> None:
    result = UpdateResult()
    assert (result.added, result.changes, result.rejected, result.conflicts) == ([], [], [], [])


def test_field_order() -> None:
    assert [f.name for f in fields(UpdateResult)] == ["added", "changes", "rejected", "conflicts"]


def test_instances_do_not_share_lists() -> None:
    first, second = UpdateResult(), UpdateResult()
    first.added.append((1,))
    first.changes.append(((1,), "name", "Ann", "Annie"))
    first.rejected.append(((2,), "new row missing ['sex']"))
    assert second == UpdateResult()


def test_keyword_construction() -> None:
    result = UpdateResult(
        added=[(1,)],
        changes=[((2,), "name", "Bo", "Bob")],
        rejected=[({"name": "Nobody"}, "no usable key")],
    )
    assert result.added == [(1,)]
    assert result.changes == [((2,), "name", "Bo", "Bob")]
    assert result.rejected == [({"name": "Nobody"}, "no usable key")]


def test_equality_compares_every_list_in_order() -> None:
    assert UpdateResult(added=[(1,), (2,)]) == UpdateResult(added=[(1,), (2,)])
    assert UpdateResult(added=[(1,), (2,)]) != UpdateResult(added=[(2,), (1,)])
    assert UpdateResult(added=[(1,)]) != UpdateResult(rejected=[((1,), "why")])


def test_rejected_accepts_keys_and_records() -> None:
    result = UpdateResult()
    result.rejected[:0] = [({"student_number": ""}, "no usable key")]
    result.rejected.append(((3,), "key matches more than one existing row"))
    assert [reason for _, reason in result.rejected] == [
        "no usable key",
        "key matches more than one existing row",
    ]


def test_repr_names_the_fields() -> None:
    assert repr(UpdateResult(added=[(1,)])) == (
        "UpdateResult(added=[(1,)], changes=[], rejected=[], conflicts=[])"
    )
