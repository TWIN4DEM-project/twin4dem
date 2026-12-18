"""Service builder persisting simulations backed by imported EA archives."""

from datetime import UTC, datetime, time

from common.models import (
    ExecutiveAggrandisementAssessment,
    ExecutiveAggrandisementAssessmentSchema,
    Simulation,
    SimulationStep,
    UserSettings,
)
import simulator.timestamps as timestamps
from ._random_simulation import RandomSimulationBuilder

_GENERATOR_EXPORT_NAME = "EaAssessmentTimestampGenerator"
_FIRST_STEP_NO = 1


class EaSimulationBuilder:
    """Create a simulation pre-populated with steps and EA assessments.

    Composes :class:`RandomSimulationBuilder` to resolve the user's default
    country and timeline, then bulk-creates ordered :class:`SimulationStep`
    and :class:`ExecutiveAggrandisementAssessment` records.

    :param settings: Target user settings owning the new simulation.
    """

    _TIMESTAMP_GENERATOR_NAME = None

    def __init__(self, settings: UserSettings) -> None:
        self._context_builder = RandomSimulationBuilder(settings)

    def __new__(cls, *args, **kwargs) -> "EaSimulationBuilder":
        ret = object.__new__(cls)
        getattr(timestamps, _GENERATOR_EXPORT_NAME)
        if cls._TIMESTAMP_GENERATOR_NAME is None:
            cls._TIMESTAMP_GENERATOR_NAME = (
                f"{timestamps.__name__}.{_GENERATOR_EXPORT_NAME}"
            )
        return ret

    def create(
        self,
        serializer,
        assessments: list[ExecutiveAggrandisementAssessmentSchema],
    ) -> Simulation:
        """Persist a simulation and its imported EA assessments and steps.

        .. note::
            Uses ``bulk_create`` for both steps and assessments so multi-year
            national archives import in a single round-trip per table.

        :param serializer: Validated simulation serializer used to save.
        :param assessments: Chronologically sorted EA assessment schemas.
        :returns: Newly created simulation instance.
        """

        simulation = serializer.save(
            **self._context_builder.context_kwargs(),
            simulation_start_date=assessments[0].publi_date,
            timestamp_generator=self._TIMESTAMP_GENERATOR_NAME,
            timestamp_generator_kwargs=None,
            step_count=len(assessments),
        )
        steps = self._create_steps(simulation, assessments)
        self._create_assessments(steps, assessments)
        return simulation

    @staticmethod
    def _create_steps(
        simulation: Simulation,
        assessments: list[ExecutiveAggrandisementAssessmentSchema],
    ) -> list[SimulationStep]:
        return SimulationStep.objects.bulk_create(
            [
                SimulationStep(
                    simulation=simulation,
                    step_no=step_no,
                    simulation_timestamp=datetime.combine(
                        item.publi_date, time.min, tzinfo=UTC
                    ),
                )
                for step_no, item in enumerate(assessments, start=_FIRST_STEP_NO)
            ]
        )

    @staticmethod
    def _create_assessments(
        steps: list[SimulationStep],
        assessments: list[ExecutiveAggrandisementAssessmentSchema],
    ) -> None:
        ExecutiveAggrandisementAssessment.objects.bulk_create(
            [
                ExecutiveAggrandisementAssessment(
                    step=step,
                    source_id=item.id,
                    title=item.title,
                    publication_date=item.publi_date,
                    act_type=item.act_type,
                    norm_score=item.norm_score,
                    source_system=item.source_system,
                    record_updated_at=item.record_updated_at,
                )
                for step, item in zip(steps, assessments)
            ]
        )
