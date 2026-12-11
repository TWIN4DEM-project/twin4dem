from abc import abstractmethod
from collections.abc import Iterator
from datetime import datetime

from common.models import Simulation


class StepTimestampGenerator(Iterator[datetime]):
    """Define the iterator interface for simulation evaluation timestamps.

    Subclasses receive the target ``simulation`` and optional ``start_step``
    at instantiation and yield one evaluation timestamp per ``next()`` call.
    Treating timestamp generation as a standard Python iterator decouples
    ``run_simulation`` from step counting and timeline advancement rules.

    :param simulation: Simulation instance providing timeline context.
    :param start_step: 1-based step number for the first yielded timestamp.
        Defaults to ``simulation.current_step + 1``.
    """

    def __init__(self, simulation: Simulation, start_step: int | None = None) -> None:
        self._simulation = simulation
        self._start_step = (
            simulation.current_step + 1 if start_step is None else start_step
        )

    @abstractmethod
    def __next__(self) -> datetime:
        """Return the evaluation timestamp for the next simulation step.

        :returns: Evaluation timestamp in ascending step order.
        """
