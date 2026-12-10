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
   stripping whitespace) never overwrite anything. Each field merges with a
   *combiner*, an `(old, new) -> value` function; ready-made ones are
   `Overwrite` (the default: the newer value wins), `Ignore` (the first value
   wins), `Add`, `LogicalOr`, `Greatest`, `Least` and `Concatenate`.
3. **`Upsert`** looks up the consolidated keys in the database, bulk-inserts the
   new ones (filling gaps from `defaults`) and bulk-updates fields whose values
   changed. A `NULL` in a nullable key field matches a stored `NULL`.
4. **`Updater`** runs the two in sequence and returns an **`UpdateResult`**
   listing the keys added, the fields changed and the records rejected.

Nothing is committed: the caller owns the transaction.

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

from hercpysert import LogicalOr, Updater


class Base(DeclarativeBase):
    pass


class Student(Base):
    __tablename__ = "student"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_number: Mapped[int] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(80))
    english_learner: Mapped[bool]


engine = create_engine("sqlite://")
Base.metadata.create_all(engine)

updater = Updater.for_model(
    Student,
    combiners={"english_learner": LogicalOr()},  # once true, stays true
    defaults={"english_learner": False},
)

rows_2024 = [{"student_number": 7, "name": "Ann Smith", "english_learner": True}]
rows_2025 = [
    {"student_number": 7, "name": "Ann Smith-Jones", "english_learner": False},
    {"student_number": 8, "name": "Bo Lee", "english_learner": ""},
    {"student_number": "", "name": "Nobody"},
]

with Session(engine) as session:
    result = updater.run(session, [*rows_2024, *rows_2025])
    session.commit()

print(result.added)
print(result.rejected)
```

**Output:**

```python
[(7,), (8,)]
[({'student_number': '', 'name': 'Nobody'}, 'no usable key')]
```

Ann's two records were merged before anything reached the database: her newer
name won, and `LogicalOr` kept her `english_learner` flag `True`. Bo's blank
flag was skipped, so the default `False` filled it in.
