"""Django ORM persistence backend for completed simulation steps."""

from __future__ import annotations

from django.db import transaction

from common.dto import SimulationStepResult, SubmodelType as SubmodelTypeDto
from common.models import (
    PathSubmodelInfo,
    Simulation,
    SimulationLogEntry,
    SimulationStep,
    SimulationSubmodelLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)

from ._base import SimulationPersistence

_MIN_REQUESTED_STEPS = 1
_SUBMODEL_TYPE_MAP = {
    SubmodelTypeDto.Cabinet: SubmodelType.EXECUTIVE,
    SubmodelTypeDto.Parliament: SubmodelType.LEGISLATIVE,
    SubmodelTypeDto.Court: SubmodelType.JUDICIARY,
}


class DjangoSimulationPersistence(SimulationPersistence):
    """Persist simulation step outcomes and validate simulation existence."""

    def can_perform_step(self, simulation_id: int, step_count: int) -> bool:
        """Return whether the target simulation exists and stays within ``step_count``.

        :param simulation_id: Target simulation primary key.
        :param step_count: Number of steps requested to run.
        :returns: ``True`` when the simulation exists and has enough remaining
            steps (or an unbounded ``step_count``).
        """
        if step_count < _MIN_REQUESTED_STEPS:
            return False
        try:
            simulation = Simulation.objects.get(pk=simulation_id)
        except Simulation.DoesNotExist:
            return False
        if simulation.step_count is None:
            return True
        return simulation.current_step + step_count <= simulation.step_count

    def persist_step(self, payload: SimulationStepResult | dict) -> None:
        """Store a completed step's submodel results and advance ``current_step``.

        Requires the corresponding :class:`SimulationStep` row to have been
        persisted before step execution.

        :param payload: Completed step DTO or camelCase dict representation.
        :raises ValueError: If ``payload`` has no submodel results or lacks
            a cabinet path result.
        :raises SimulationStep.DoesNotExist: If no ``SimulationStep`` exists
            for ``(simulation_id, step_no)``.
        """
        step_result = self._coerce_input_arg(payload)
        if not step_result.results:
            raise ValueError("simulation step has no submodel results to persist")
        with transaction.atomic():
            self._save_step_outcome(step_result)

    def _save_step_outcome(self, step_result: SimulationStepResult) -> None:
        simulation = Simulation.objects.select_for_update().get(
            pk=step_result.simulation_id
        )
        step = SimulationStep.objects.get(
            simulation=simulation, step_no=step_result.step_no
        )
        simulation.current_step = step_result.step_no
        simulation.save(update_fields=["current_step"])
        log_entry = self._create_log_entry(step, step_result)
        self._create_submodel_entries(log_entry, step_result.results)

    def _create_log_entry(
        self, step: SimulationStep, step_result: SimulationStepResult
    ) -> SimulationLogEntry:
        final_result = step_result.results[-1]
        return SimulationLogEntry.objects.create(
            step=step,
            approved=final_result.approved,
            last_decision_type=_SUBMODEL_TYPE_MAP[final_result.type],
            aggrandisement_path=self._get_aggrandisement_path(step_result),
        )

    def _create_submodel_entries(
        self, log_entry: SimulationLogEntry, results: list
    ) -> None:
        for result in results:
            SimulationSubmodelLogEntry.objects.create(
                log_entry=log_entry,
                submodel_type=_SUBMODEL_TYPE_MAP[result.type],
                approved=result.approved,
                additional_info=self._build_submodel_info(result),
            )

    @staticmethod
    def _get_aggrandisement_path(step_result: SimulationStepResult) -> str | None:
        try:
            return next(
                r.path for r in step_result.results if r.type == SubmodelTypeDto.Cabinet
            )
        except StopIteration:
            raise ValueError(
                "simulation step has no cabinet result for aggrandisement path"
            )

    @staticmethod
    def _build_submodel_info(result):
        match result.type:
            case SubmodelTypeDto.Cabinet:
                return PathSubmodelInfo(votes=result.votes, path=result.path)
            case SubmodelTypeDto.Parliament | SubmodelTypeDto.Court:
                return VbarSubmodelInfo(votes=result.votes, vbar=result.vbar)
            case _:
                raise ValueError(
                    "simulation step result has no path or vbar to persist"
                )

    @staticmethod
    def _coerce_input_arg(payload) -> SimulationStepResult:
        if isinstance(payload, SimulationStepResult):
            return payload
        if isinstance(payload, dict):
            return SimulationStepResult.model_validate(
                payload, by_alias=True, by_name=True
            )
        raise ValueError(f"Unsupported step payload type: {type(payload)}")
