# API Reference

## Pipeline

```{eval-rst}
.. autoclass:: hercpysert.Updater

.. autoclass:: hercpysert.Consolidator

.. autoclass:: hercpysert.Upsert

.. autoclass:: hercpysert.UpdateResult
```

## Model Introspection

```{eval-rst}
.. autoclass:: hercpysert.Inspector
```

## Combiners

```{eval-rst}
.. automodule:: hercpysert.combiners
   :no-members:

.. autoclass:: hercpysert.Overwrite

.. autoclass:: hercpysert.Ignore

.. autoclass:: hercpysert.Add

.. autoclass:: hercpysert.LogicalOr

.. autoclass:: hercpysert.Greatest

.. autoclass:: hercpysert.Least

.. autoclass:: hercpysert.Concatenate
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
```
