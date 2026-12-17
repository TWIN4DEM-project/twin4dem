"""Fixed-interval step timestamp generator anchored on simulation steps."""

from datetime import UTC, datetime, time, timedelta

from django.conf import settings

from common.models import Simulation, SimulationStep

from ._base import StepTimestampGenerator

_FIRST_STEP_NO = 1
_MIN_STEP_INTERVAL_DAYS = 1


class FixedDeltaTimestampGenerator(StepTimestampGenerator):
    """Advance evaluation timestamps by a fixed interval per step.

    .. note::
        Step 1 anchors on midnight UTC of ``Simulation.simulation_start_date``.
        Later steps anchor on the latest persisted
        ``SimulationStep.simulation_timestamp`` preceding ``start_step``
        (falling back to ``simulation_start_date`` offset by step index when
        no prior step exists), keeping multi-step batches and repeated
        single-step calls aligned without mutable cursor state.

    :param simulation: Simulation instance providing timeline context.
    :param start_step: 1-based step number for the first yielded timestamp.
        Defaults to ``simulation.current_step + 1``.
    :param time_delta: Interval added between consecutive steps. Overrides
        ``days`` and ``settings.STEP_TIME_DELTA`` when provided.
    :param days: Optional interval length in whole days (must be ``>= 1``).
        Used when ``time_delta`` is ``None``; defaults to ``None``, falling back
        to ``settings.STEP_TIME_DELTA``.
    :raises ValueError: If ``days`` is less than ``1``.
    """

    def __init__(
        self,
        simulation: Simulation,
        start_step: int | None = None,
        time_delta: timedelta | None = None,
        *,
        days: int | None = None,
    ) -> None:
        super().__init__(simulation, start_step=start_step)
        self._time_delta = self._resolve_time_delta(time_delta, days)
        self._current = self._resolve_start_timestamp()

    @staticmethod
    def _resolve_time_delta(
        time_delta: timedelta | None, days: int | None
    ) -> timedelta:
        if time_delta is not None:
            return time_delta
        if days is None:
            return settings.STEP_TIME_DELTA
        if days < _MIN_STEP_INTERVAL_DAYS:
            raise ValueError("days must be at least 1")
        return timedelta(days=days)

    def __next__(self) -> datetime:
        """Return the current step timestamp and advance by the delta.

        :returns: Evaluation timestamp for the next simulation step.
        """
        current = self._current
        self._current += self._time_delta
        return current

    def _default_start_timestamp(self) -> datetime:
        return datetime.combine(
            self._simulation.simulation_start_date, time.min, tzinfo=UTC
        )

    def _resolve_start_timestamp(self) -> datetime:
        if self._start_step <= _FIRST_STEP_NO:
            return self._default_start_timestamp()
        last_step = self._latest_step()
        if last_step is None:
            offset = self._start_step - _FIRST_STEP_NO
            return self._default_start_timestamp() + offset * self._time_delta
        step_gap = self._start_step - last_step.step_no
        return last_step.simulation_timestamp + step_gap * self._time_delta

    def _latest_step(self) -> SimulationStep | None:
        return (
            SimulationStep.objects.filter(
                simulation=self._simulation,
                step_no__lt=self._start_step,
            )
            .order_by("-step_no")
            .first()
        )
