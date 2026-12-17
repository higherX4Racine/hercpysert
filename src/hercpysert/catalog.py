## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Combiners and comparers by name, for settings written as plain data.

A configuration file can't hold a Python object, so it names one instead:
``"Greatest"`` for ``Greatest()``, or ``{"name": "Rounded", "places": 2}``
for ``Rounded(places=2)``. A :class:`Catalog` turns such an entry into the
object. :data:`COMBINERS` and :data:`COMPARERS` hold hercpysert's own; add a
custom one with :meth:`Catalog.register`, or build your own Catalog.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from .combiners import Add, Concatenate, Greatest, Ignore, Least, LogicalOr, Overwrite, Review
from .comparers import CaseInsensitive, Exact, Rounded, Trimmed, UtcNaive
from .typedefs import Combiner, Comparer

type Entry = str | Mapping[str, Any]
r"""A name, or a mapping with a ``"name"`` and the keyword arguments to build it with."""


class Catalog[T]:
    r"""Builders of one kind of object, such as combiners, by name.

    A builder is anything callable that makes the object: usually its class.
    Its name is the builder's ``__name__`` unless it is registered under
    another.

    Parameters
    ----------
    kind: str
        What the builders make, such as ``"combiner"``; used in error messages.
    builders: Iterable[Callable[..., T]]
        The builders to start with, each under its ``__name__``.
    """

    def __init__(self, kind: str, builders: Iterable[Callable[..., T]] = ()) -> None:
        self.kind = kind
        self._builders: dict[str, Callable[..., T]] = {}
        for builder in builders:
            self.register(builder)

    def register[B: Callable[..., Any]](self, builder: B, name: str | None = None) -> B:
        r"""Add ``builder`` under ``name``, or under its ``__name__``.

        Returns ``builder`` unchanged, so it can decorate a class.

        Raises
        ------
        ValueError
            If the name is already taken.
        """
        name = name or builder.__name__
        if name in self._builders:
            raise ValueError(f"there is already a {self.kind} named {name!r}")
        self._builders[name] = builder
        return builder

    @property
    def names(self) -> list[str]:
        r"""Every registered name, sorted."""
        return sorted(self._builders)

    def __contains__(self, name: object) -> bool:
        return name in self._builders

    def build(self, entry: Entry) -> T:
        r"""Make the object that ``entry`` names.

        Raises
        ------
        TypeError
            If ``entry`` isn't a name or a mapping, or its arguments don't
            fit the builder.
        ValueError
            If ``entry`` has no name, or names nothing in the catalog.
        """
        if isinstance(entry, str):
            name, arguments = entry, {}
        elif isinstance(entry, Mapping):
            arguments = dict(entry)
            name = arguments.pop("name", None)
            if name is None:
                raise ValueError(f"a {self.kind} given as a mapping needs a 'name'")
        else:
            raise TypeError(
                f"a {self.kind} must be a name or a mapping with a 'name', "
                f"not {type(entry).__name__}"
            )
        if name not in self._builders:
            raise ValueError(f"no {self.kind} named {name!r}; expected one of {self.names}")
        return self._builders[name](**arguments)


COMBINERS: Catalog[Combiner] = Catalog(
    "combiner", (Add, Concatenate, Greatest, Ignore, Least, LogicalOr, Overwrite, Review)
)
r"""hercpysert's combiners, by class name."""

COMPARERS: Catalog[Comparer] = Catalog(
    "comparer", (CaseInsensitive, Exact, Rounded, Trimmed, UtcNaive)
)
r"""hercpysert's comparers, by class name."""
