# hercpysert

[![GitHub Repository](https://img.shields.io/badge/GitHub-hercpysert-181717?logo=github)](https://github.com/higherX4Racine/hercpysert)
[![Organization](https://img.shields.io/badge/Org-higherX4Racine-181717?logo=github)](https://github.com/higherX4Racine/)

-----

**Consolidate row-like records from many sources and upsert them through the SQLAlchemy ORM.**

`hercpysert` reconciles a new batch of records with the rows already in a
database. Records that describe the same entity, such as one student appearing
in several years of exports, are merged by per-field rules, first with each
other and then with the stored row, so a conflict inside the batch and a
conflict with the database are settled the same way. New records are inserted
and only the fields whose merged values changed are updated. It works with any
SQLAlchemy 2 declarative model and learns everything it needs from the model's
mapping.

---

## How It Works

1. **`Inspector`** reads a mapped class and finds its primary key, its unique
   constraint (at most one besides the primary key, of one or more columns),
   the nullable fields in that constraint, the remaining "unconstrained" fields,
   the fields a new row must supply, and its foreign keys.
2. **`Merger`** holds the per-field rules that Consolidator and Upsert inherit:
   `merge(field, older, newer)` combines two values, and `compare(field,
   value)` decides whether two values are the same. A blank value (`None` or
   `""`) never overwrites anything.
3. **Screens**, if you give any, check or change the records first. A screen
   is any `(session, records, result) -> records` callable that passes on
   the records it accepts and adds the rest to `result.rejected`. **`Lookups`**
   is one: it fills fields from stored rows of other models, such as a `course_id` found from a record's course number.
   The database matches the values, so a filled field can be part of the
   key. A record whose value matches no stored row, or several rows that
   disagree, is rejected with a reason such as `no Course with number 'M1'`.
4. **`Consolidator`** walks records in the order you give them, oldest first,
   and merges them into one record per key, after stripping leading and
   trailing whitespace from string values (see
   [Blank values and whitespace](#blank-values-and-whitespace)).
5. **`Upsert`** sends the consolidated keys to the database, which matches
   them to stored rows by its own rules. It bulk-inserts the new ones (filling
   gaps from `defaults`). For each existing row it merges the incoming values
   into the stored ones, treating the stored row as the oldest record, and
   bulk-updates the fields whose merged values changed. A `NULL` in a nullable
   key field matches a stored `NULL`.

   A primary key that isn't the key, such as a person ID from the source
   system when a student number is the key, is **carried**: a new row keeps
   the supplied value, a stored row's value never changes, and a differing
   value is reported as a conflict, the way `Review` reports one. A new row
   is rejected if its supplied primary key already belongs to another row.

   Before writing anything, Upsert rejects each record whose foreign key
   points at a row that isn't stored, with a reason such as `no Member with
   id 7`, instead of letting the database refuse the whole batch. The
   database decides what matches, a blank or partly blank foreign key isn't
   checked, and a record can't refer to another record in the same batch, so
   load the tables a model refers to first. Pass `check_references=False` to
   skip the check.
6. **`Updater`** runs the screens, the Consolidator and the Upsert in
   sequence, each adding to one **`UpdateResult`** that lists the keys added,
   the fields changed, the records rejected and the conflicts found in
   `Review` fields.
7. **`Plan`** runs several Updaters in one session, each after the models it
   reads from have been loaded.

Nothing is committed: the caller owns the transaction.

### Blank values and whitespace

Records often come from text files, so hercpysert cleans their values the
same way everywhere:

* **Strings are stripped.** The Consolidator and the Lookups remove leading
  and trailing whitespace from every string value, key fields included,
  before comparing or storing it. The stripped value is what gets written:
  `" Ann "` is stored as `"Ann"`, and `" A1"` and `"A1"` are the same key.
  Other types are left as they are.
* **`None` and `""` are blank,** and so is a string of only whitespace,
  because it is stripped to `""` first.
* **A blank value carries no information.** It never overwrites a stored
  value, never reaches a combiner and never counts as a conflict. A blank
  key field makes the record unusable ("no usable key"), unless its column
  is nullable, in which case the key holds `NULL`. A blank lookup value fills
  its field with `None`, and a blank foreign key isn't checked.
* **Stored values aren't cleaned.** A stored `" Ann "` stays as it is until a
  new value replaces it, and a stored `""` counts as blank, so any incoming
  value fills it.

`Upsert` expects a Consolidator's output and doesn't strip values itself;
call it through an `Updater`, or consolidate first. To compare values while
ignoring padding without changing them, use the `Trimmed` comparer.

### Field settings

Each field can have a `FieldSettings` with two parts:

* a **combiner**, an `(old, new) -> value` function that merges a field's
  values: `Overwrite` (the default: the newer value wins), `Ignore` (the first
  value wins), `Review`, `Add`, `LogicalOr`, `Greatest`, `Least` and
  `Concatenate`;
* a **comparer**, a `value -> comparable` function that decides when two
  values are the same: `Exact` (the default), `CaseInsensitive`, `Trimmed`,
  `Rounded` and `UtcNaive`.

The Consolidator merges records whose keys compare the same, and Upsert only
writes merged values that compare differently from what is stored.

Because the stored row is merged like the oldest record, loading several files
one run at a time gives the same rows as loading them all in one run. The one
exception is loading the same record twice: `Overwrite`, `Ignore`,
`LogicalOr`, `Greatest` and `Least` give the same result, but `Add` and
`Concatenate` count the record again.

### Settings from a configuration file

Settings can also be written as plain data, such as a JSON file, by naming
combiners and comparers. A name alone builds the class with no arguments; a
mapping with a `"name"` passes its other keys as keyword arguments:

```python
updater = Updater.from_dict(Enrollment, {
    "field_settings": {
        "end_date": {"combiner": "Greatest"},
        "score": {"comparer": {"name": "Rounded", "places": 2}},
    },
    "defaults": {"sped": False},
})
```

`FieldSettings.from_dict` reads one field's entry, and
`field_settings_from_dict` reads a mapping of them. A mistake's notes say where
it is, such as `in field_settings.score`. Names are looked up in the `Catalog`s
`COMBINERS` and `COMPARERS`; `COMBINERS.register(MyCombiner)` adds your own, or
pass your own `Catalog` to any of these functions.

### Query size

Upsert, its foreign key checks and the Lookups each send a batch's keys to
the database in as few queries as they can. A `Batching` sets how big one
query may be: `max_parameters` bound parameters and `max_keys` keys, each of
which is one `SELECT` in a `UNION ALL`. By default they read the limits from
the database when a batch runs. Only SQLite reports its limits, so for other
databases pass one yourself:

```python
updater = Updater.for_model(Enrollment, batching=Batching(max_parameters=2000, max_keys=500))
```

In `Updater.from_dict`, write it as `"batching": {"max_parameters": 2000,
"max_keys": 500}`. Smaller limits make more, smaller queries.

### Lookups

```python
from hercpysert import Lookup, Updater

updater = Updater.for_model(
    Section,
    lookups=[Lookup("course_id", Course.number, Course.id, source="course_number")],
)
```

Each `Lookup` fills `field` from the stored row whose `match` equals the
record's `source` value (`field` itself if no source is given). `match` and
`result` must belong to one model. In `Updater.from_dict`, write a lookup as
`{"field": "course_id", "match": "Course.number", "result": "Course.id",
"source": "course_number"}`; model names are found among the models that
share the updated model's declarative base.

### Screens

A screen checks or changes records before they are consolidated. It is any
callable that takes the session, the records and the batch's `UpdateResult`,
returns the records that pass, and adds each record it refuses to
`result.rejected` with the reason. It may also turn one record into several,
or into none:

```python
def no_test_students(session, records, result):
    kept = []
    for record in records:
        if record.get("family_name") == "TEST":
            result.rejected.append((record, "a test student"))
        else:
            kept.append(record)
    return kept

updater = Updater.for_model(Student, screens=[no_test_students], lookups=[...])
```

`Updater.for_model` runs `screens` in order and then the `lookups`, so a screen
can supply the values the lookups look up. Screens are code, so
`Updater.from_dict` takes only lookups.

### Conflicts for review

Some disagreements should be settled by a person, not by a rule. Give such a
field `FieldSettings(combiner=Review())`. Like `Ignore`, `Review` keeps the
older value: the first record's within a batch, and the stored value against
the database. Unlike `Ignore`, each newer value that differs under the field's
comparer is listed in `UpdateResult.conflicts` as `(key, field, kept,
reported)`, with conflicts within the batch before conflicts with stored rows.
A blank value never conflicts, so `Review` still fills a field that was empty. Settings are
checked against the model when the Consolidator and Upsert are built, so a
misspelled field, a combiner on a key field, or a comparer that doesn't fit a
column's type fails before any data is read.

**Write settings for the database you use.** Databases differ in how they
compare and return values: a case-insensitive collation calls `'abc'` and
`'ABC'` the same key, a `NUMERIC` column returns a `Decimal` for the `float`
you stored, and SQLite drops time zones. Settings such as
`FieldSettings(comparer=CaseInsensitive())` record those facts in your code,
which also shows what to revisit when moving to another database.

### Loading several models

Models that refer to each other must be loaded parents first, so that lookups
and foreign key checks find the rows they need. A `Plan` works out that order:

```python
from hercpysert import Plan, Step, Updater

plan = Plan([
    Step("Sections", Updater.for_model(Section, lookups=[...]), read_sections),
    Step("Courses", Updater.for_model(Course), read_courses),
    Step("Students", Updater.for_model(Student), read_students),
])
plan.names  # ["Courses", "Sections", "Students"]
for name, result in plan.run(session):
    print(name, len(result.added), len(result.rejected))
```

Each step's `Updater.needs` names the models it reads: those its foreign keys
point at and those its lookups search. A step goes after every step that
writes one of them, and a step that writes a subclass counts as writing its
base class too. A model no step writes is taken to be loaded already. Name any
other dependency, such as a table a custom screen reads, in `Step(...,
after=("Courses",))`. Otherwise the steps keep the order you gave them, and a
cycle is refused when the Plan is built.

Each step's records come from a function that is called only when the step
runs, so files are opened one at a time. `run` yields each step's name and
result as it finishes, so you decide what to report and whether to go on;
`dict(plan.run(session))` runs them all. Every step writes in the same
session, and nothing is committed.

### Checking field names

A record field that the model doesn't have is ignored, so a misspelled one
loses its values without any error. Name the fields your records fill, and
the Updater checks them when it is built:

```python
updater = Updater.for_model(Member, fields=["number", "name", "nickame"])
# ValueError: records can't fill Member.nickame (did you mean nickname or name?)
```

In `Updater.from_dict`, write `"fields": ["number", "name"]`. Leave out a
lookup's `source`, which isn't a model field. The fields records can fill are
`Inspector.writable_fields`: the primary keys, the key fields and the
unconstrained fields, but not the polymorphic discriminator, which the ORM sets.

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
    updater.run(session, rows_2024)
    session.commit()

with Session(engine) as session:
    result = updater.run(session, rows_2025)
    session.commit()

print(result.added)
print(result.changes)
print(result.rejected)
```

**Output:**

```python
[(8,)]
[((7,), 'name', 'Ann Smith', 'Ann Smith-Jones')]
[({'student_number': '', 'name': 'Nobody'}, 'no usable key')]
```

Ann's 2025 record was merged into her stored row by the same rules that would
have merged it with her 2024 record if both files had been loaded in one run:
her newer name won, and `LogicalOr` kept her `english_learner` flag `True`.
Her email's new capitalization isn't a change: `CaseInsensitive` compares it
as the same. Bo's blank flag was skipped, so the default `False` filled it in.
