## Copyright (C) 2026 by Higher Expectations for Racine County
r"""Update several models in one run, each after the models it reads from."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from .typedefs import Record
from .update_result import UpdateResult
from .updater import Updater


@dataclass(frozen=True)
class Step:
    r"""One model's update in a :class:`Plan`: an Updater and where its records come from.

    Attributes
    ----------
    name: str
        Names the step in the Plan's results and in other steps' ``after``.
    updater: Updater
        Writes the step's records.
    records: Callable[[], Iterable[Record]]
        Called when the step runs, and not before, to get its records; for
        example a function that opens and parses the step's files.
    after: tuple[str, ...]
        Names of other steps this one must follow, beyond those
        :attr:`Updater.needs` implies: for example the steps that load what a
        custom screen reads.
    """

    name: str
    updater: Updater
    records: Callable[[], Iterable[Record]]
    after: tuple[str, ...] = ()


class Plan:
    r"""Run several Updaters in one session, each after the steps it depends on.

    A step depends on every other step whose model it needs (see
    :attr:`Updater.needs`): a step that writes a subclass, such as Coach,
    counts as writing its base class, such as Person, too. It also depends on
    the steps it names in ``after``. A model that no step writes, such as a
    table seeded beforehand, is taken to be loaded already. Steps that could
    go in either order keep the order they were given in.

    Every step writes in the same session, so later steps' lookups and
    foreign key checks see the rows earlier steps wrote. Nothing is
    committed: that is up to the caller.

    Parameters
    ----------
    steps: Iterable[Step]
        The steps, in the order to use where dependencies allow.

    Raises
    ------
    ValueError
        If two steps share a name, a step's ``after`` names an unknown step
        or itself, or some steps each depend on another, so none of them can
        go first.
    """

    def __init__(self, steps: Iterable[Step]) -> None:
        self.steps = tuple(steps)
        names = [step.name for step in self.steps]
        if duplicates := sorted({n for n in names if names.count(n) > 1}):
            raise ValueError(f"steps must have different names; these repeat: {duplicates}")
        for step in self.steps:
            if unknown := sorted(set(step.after) - set(names)):
                raise ValueError(f"step {step.name!r} follows unknown steps {unknown}")
            if step.name in step.after:
                raise ValueError(f"step {step.name!r} can't follow itself")
        self.order: tuple[Step, ...] = self._ordered()

    def depends_on(self, step: Step) -> set[str]:
        r"""The names of the other steps that ``step`` must follow."""
        needs = step.updater.needs
        writers = {
            other.name
            for other in self.steps
            if any(issubclass(other.updater.model, model) for model in needs)
        }
        return (writers | set(step.after)) - {step.name}

    def _ordered(self) -> tuple[Step, ...]:
        r"""The steps, each after those it depends on, otherwise in the order given."""
        waits_for = {step.name: self.depends_on(step) for step in self.steps}
        done: set[str] = set()
        ordered: list[Step] = []
        while len(ordered) < len(self.steps):
            ready = next(
                (s for s in self.steps if s.name not in done and waits_for[s.name] <= done),
                None,
            )
            if ready is None:
                stuck = [s.name for s in self.steps if s.name not in done]
                raise ValueError(
                    f"these steps each depend on another, so none can go first: {stuck}"
                )
            ordered.append(ready)
            done.add(ready.name)
        return tuple(ordered)

    @property
    def names(self) -> Sequence[str]:
        r"""The steps' names, in the order they run."""
        return [step.name for step in self.order]

    def run(self, session: Session) -> Iterator[tuple[str, UpdateResult]]:
        r"""Run each step in order, yielding its name and result as it finishes.

        A step's records are read only when its turn comes. The caller decides
        what to report and whether to go on: ``dict(plan.run(session))``
        runs every step and collects the results.
        """
        for step in self.order:
            yield step.name, step.updater.run(session, step.records())
