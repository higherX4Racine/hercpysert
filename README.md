# hercpysert

[![GitHub Repository](https://img.shields.io/badge/GitHub-hercpysert-181717?logo=github)](https://github.com/higherX4Racine/hercpysert)
[![Organization](https://img.shields.io/badge/Org-higherX4Racine-181717?logo=github)](https://github.com/higherX4Racine/)

-----

**Consolidate row-like records from many sources and upsert them through the SQLAlchemy ORM.**

`hercpysert` merges records that describe the same entity, such as one student
appearing in several years of exports, into one record per key, then inserts the
new ones and updates only the fields that changed. It works with any
SQLAlchemy 2 declarative model and learns everything it needs from the model's
mapping.

---

## How It Works

1. **`Inspector`** reads a mapped class and finds its primary key, its unique
   constraint (at most one besides the primary key, of one or more columns),
   the nullable fields in that constraint, the remaining "unconstrained" fields,
   and the fields a new row must supply.
2. **`Consolidator`** walks records in the order you give them, oldest first,
   and folds them into one record per key. Blank values (`None` or `""`, after
   stripping whitespace) never overwrite anything.
3. **`Upsert`** sends the consolidated keys to the database, which matches
   them to stored rows by its own rules. It bulk-inserts the new ones (filling
   gaps from `defaults`) and bulk-updates fields whose values changed. A `NULL`
   in a nullable key field matches a stored `NULL`.
4. **`Updater`** runs the two in sequence and returns an **`UpdateResult`**
   listing the keys added, the fields changed and the records rejected.

Nothing is committed: the caller owns the transaction.

### Field settings

Each field can have a `FieldSettings` with two parts:

* a **combiner**, an `(old, new) -> value` function that merges a field's
  values: `Overwrite` (the default: the newer value wins), `Ignore` (the first
  value wins), `Add`, `LogicalOr`, `Greatest`, `Least` and `Concatenate`;
* a **comparer**, a `value -> comparable` function that decides when two
  values are the same: `Exact` (the default), `CaseInsensitive`, `Trimmed`,
  `Rounded` and `UtcNaive`.

The Consolidator merges records whose keys compare the same, and Upsert only
writes values that compare differently from what is stored. Settings are
checked against the model when the Consolidator and Upsert are built, so a
misspelled field, a combiner on a key field, or a comparer that doesn't fit a
column's type fails before any data is read.

**Write settings for the database you use.** Databases differ in how they
compare and return values: a case-insensitive collation calls `'abc'` and
`'ABC'` the same key, a `NUMERIC` column returns a `Decimal` for the `float`
you stored, and SQLite drops time zones. Settings such as
`FieldSettings(comparer=CaseInsensitive())` record those facts in your code,
which also shows what to revisit when moving to another database.

---

## Installation

Requires **Python 3.12+** and **SQLAlchemy 2.1+**.

```bash
pip install git+https://github.com/higherX4Racine/hercpysert.git
```

---

## Quickstart

```python
from sqlalchemy import String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from hercpysert import CaseInsensitive, FieldSettings, LogicalOr, Updater


class Base(DeclarativeBase):
    pass


class Student(Base):
    __tablename__ = "student"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_number: Mapped[int] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(80))
    english_learner: Mapped[bool]


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)

updater = Updater.for_model(
    Student,
    field_settings={
        "english_learner": FieldSettings(combiner=LogicalOr()),  # once true, stays true
        "email": FieldSettings(comparer=CaseInsensitive()),  # ignore changes of case
    },
    defaults={"english_learner": False},
)

rows_2024 = [
    {"student_number": 7, "name": "Ann Smith", "email": "ann@example.org", "english_learner": True}
]
rows_2025 = [
    {"student_number": 7, "name": "Ann Smith-Jones", "email": "Ann@Example.org", "english_learner": False},
    {"student_number": 8, "name": "Bo Lee", "english_learner": ""},
    {"student_number": "", "name": "Nobody"},
]

with Session(engine) as session:
    result = updater.run(session, [*rows_2024, *rows_2025])
    session.commit()

print(result.added)
print(result.rejected)

with Session(engine) as session:
    result = updater.run(session, rows_2025)

print(result.changes)
```

**Output:**

```python
[(7,), (8,)]
[({'student_number': '', 'name': 'Nobody'}, 'no usable key')]
[((7,), 'english_learner', True, False)]
```

Ann's two records were merged before anything reached the database: her newer
name won, and `LogicalOr` kept her `english_learner` flag `True`. Bo's blank
flag was skipped, so the default `False` filled it in.

Running the 2025 file again on its own changes Ann's flag, because
`LogicalOr` only combines records within one run. Her email's new
capitalization isn't a change: `CaseInsensitive` compares it as the same.
