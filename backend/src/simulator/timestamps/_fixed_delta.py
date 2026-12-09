from datetime import datetime, timedelta

from django.conf import settings

from common.models import Simulation, SimulationLogEntry

from ._base import StepTimestampGenerator

_FIRST_STEP_NO = 1


class FixedDeltaTimestampGenerator(StepTimestampGenerator):
    """Advance evaluation timestamps by a fixed interval per step.

    Step 1 anchors on ``Simulation.valid_at``. Later steps anchor on the
    latest persisted ``SimulationLogEntry.valid_at`` preceding ``start_step``
    (falling back to ``Simulation.valid_at`` offset by step index when
    earlier logs have no timestamp), keeping multi-step batches and repeated
    single-step calls aligned without mutable cursor state.

    :param simulation: Simulation instance providing timeline context.
    :param start_step: 1-based step number for the first yielded timestamp.
        Defaults to ``simulation.current_step + 1``.
    :param time_delta: Interval added between consecutive steps. Defaults
        to ``settings.STEP_TIME_DELTA``.
    """

    def __init__(
        self,
        simulation: Simulation,
        start_step: int | None = None,
        time_delta: timedelta | None = None,
    ) -> None:
        super().__init__(simulation, start_step=start_step)
        self._time_delta = (
            settings.STEP_TIME_DELTA if time_delta is None else time_delta
        )
        self._current = self._resolve_start_timestamp()

    def __next__(self) -> datetime:
        """Return the current step timestamp and advance by the delta.

        :returns: Evaluation timestamp for the next simulation step.
        """
        current = self._current
        self._current += self._time_delta
        return current

    def _resolve_start_timestamp(self) -> datetime:
        if self._start_step <= _FIRST_STEP_NO:
            return self._simulation.valid_at
        last_log = self._latest_logged_step()
        if last_log is None:
            offset = self._start_step - _FIRST_STEP_NO
            return self._simulation.valid_at + offset * self._time_delta
        step_gap = self._start_step - last_log.step_no
        return last_log.valid_at + step_gap * self._time_delta

    def _latest_logged_step(self) -> SimulationLogEntry | None:
        return (
            SimulationLogEntry.objects.filter(
                simulation=self._simulation,
                step_no__lt=self._start_step,
                valid_at__isnull=False,
            )
            .order_by("-step_no")
            .first()
        )
