"""Step timestamp generator backed by imported EA assessment dates."""

from datetime import UTC, datetime, time

from common.models import ExecutiveAggrandisementAssessment, Simulation

from ._base import StepTimestampGenerator


class EaAssessmentTimestampGenerator(StepTimestampGenerator):
    """Look up each step's timestamp from its linked EA assessment.

    .. note::
        Timestamps come from ``ExecutiveAggrandisementAssessment.publication_date``
        at midnight UTC rather than ``SimulationStep.simulation_timestamp`` so
        re-evaluating a step always reflects the authoritative legal document
        publication date. Iteration terminates via ``StopIteration`` once no
        assessment exists for the next step number.

    :param simulation: Simulation instance owning the imported steps.
    :param start_step: 1-based step number for the first yielded timestamp.
        Defaults to ``simulation.current_step + 1``.
    """

    def __init__(self, simulation: Simulation, start_step: int | None = None) -> None:
        super().__init__(simulation, start_step=start_step)
        self._next_step = self._start_step

    def __next__(self) -> datetime:
        """Return the midnight UTC publication timestamp for the next step.

        :returns: Evaluation timestamp from the linked EA assessment.
        :raises StopIteration: When no assessment exists for the next step.
        """
        try:
            assessment = ExecutiveAggrandisementAssessment.objects.get(
                step__simulation=self._simulation,
                step__step_no=self._next_step,
            )
        except ExecutiveAggrandisementAssessment.DoesNotExist as exc:
            raise StopIteration from exc
        self._next_step += 1
        return datetime.combine(assessment.publication_date, time.min, tzinfo=UTC)
