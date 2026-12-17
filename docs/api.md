# API Reference

## Pipeline

```{eval-rst}
.. autoclass:: hercpysert.Updater

.. autoclass:: hercpysert.Consolidator

.. autoclass:: hercpysert.Upsert

.. autoclass:: hercpysert.UpdateResult

.. autoclass:: hercpysert.Merger
   :members: merge, conflicts, compare
```

## Several Models

```{eval-rst}
.. autoclass:: hercpysert.Plan

.. autoclass:: hercpysert.Step
```

## Model Introspection

```{eval-rst}
.. autoclass:: hercpysert.Inspector

.. autoclass:: hercpysert.Reference
```

## Query Size

```{eval-rst}
.. autoclass:: hercpysert.Batching
```

## Screens

```{eval-rst}
.. autoclass:: hercpysert.Screen
   :members: __call__
```

## Lookups

```{eval-rst}
.. automodule:: hercpysert.lookups
   :no-members:

.. autoclass:: hercpysert.Lookup

.. autoclass:: hercpysert.Lookups
```

## Reference Checks

```{eval-rst}
.. autoclass:: hercpysert.ReferenceCheck
```

## Field Settings

```{eval-rst}
.. autoclass:: hercpysert.FieldSettings
```

## Settings from Data

```{eval-rst}
.. automodule:: hercpysert.catalog
   :no-members:

Build a whole Updater this way with :meth:`hercpysert.Updater.from_dict`.

.. autofunction:: hercpysert.field_settings_from_dict

.. autoclass:: hercpysert.Catalog
   :members: register, build, names

.. autodata:: hercpysert.COMBINERS
   :no-value:

.. autodata:: hercpysert.COMPARERS
   :no-value:
```

## Combiners

```{eval-rst}
.. automodule:: hercpysert.combiners
   :no-members:

.. autoclass:: hercpysert.Overwrite

.. autoclass:: hercpysert.Ignore

.. autoclass:: hercpysert.Review

.. autoclass:: hercpysert.Add

.. autoclass:: hercpysert.LogicalOr

.. autoclass:: hercpysert.Greatest

.. autoclass:: hercpysert.Least

.. autoclass:: hercpysert.Concatenate
```

## Comparers

```{eval-rst}
.. automodule:: hercpysert.comparers
   :no-members:

.. autoclass:: hercpysert.Exact

.. autoclass:: hercpysert.CaseInsensitive

.. autoclass:: hercpysert.Trimmed

.. autoclass:: hercpysert.Rounded

.. autoclass:: hercpysert.UtcNaive
```

## Type Aliases

```{eval-rst}
.. py:type:: hercpysert.Record
   :canonical: dict[str, typing.Any]

   One row's values, keyed by the ORM attribute names of a model.

.. py:type:: hercpysert.Key
   :canonical: tuple[typing.Any, ...]

   The values of a model's key fields, in ``Inspector.key_fields`` order.

.. py:type:: hercpysert.FieldNames
   :canonical: tuple[str, ...]

   An ordered collection of ORM attribute names.

.. py:type:: hercpysert.Combiner
   :canonical: collections.abc.Callable[[typing.Any, typing.Any], typing.Any]

   Merges an older and a newer value of one field: ``(old, new) -> combined``.

.. py:type:: hercpysert.Comparer
   :canonical: collections.abc.Callable[[typing.Any], typing.Any]

   Puts a value into the form it is compared in: ``value -> comparable``.

.. py:type:: hercpysert.Conflict
   :canonical: tuple[hercpysert.Key, str, typing.Any, typing.Any]

   A disagreement a Review field reported: ``(key, field, kept, reported)``.
```
