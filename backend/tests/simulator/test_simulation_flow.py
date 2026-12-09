from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from celery import Task
from django.conf import settings

from common.dto import SimulationStepResult
from common.models import SimulationLogEntry, InstitutionBranch
from simulator.persistence import get_simulation_persistence
from simulator.tasks import executive_submodel, run_simulation, subsequent_submodel


@pytest.mark.django_db
def test_step_by_step_simulation_persists_flow(load_simulation, simulation_institution):
    simulation = load_simulation(
        "complete/legislative_simulation.json", simulation_id=1
    )
    cabinet = simulation_institution(simulation, InstitutionBranch.EXECUTIVE)

    # always take the legislative path, so the parliament votes in every step
    simulation.user_settings.legislative_path_probability = 1.0
    cabinet.ministers.all().update(
        personal_opinion=1, appointing_group_opinion=1, supporting_group_opinion=1
    )
    simulation.office_retention_sensitivity = 25.0
    simulation.save(update_fields=["office_retention_sensitivity"])
    simulation.user_settings.abstention_threshold = 0.0
    simulation.user_settings.save(
        update_fields=["abstention_threshold", "legislative_path_probability"]
    )

    persistence = get_simulation_persistence()
    step_count = 3
    for step_no in range(1, step_count + 1):
        step_input = SimulationStepResult(
            step_no=step_no, simulation_id=simulation.id, results=[]
        ).model_dump(mode="json", by_alias=True)

        step_result = executive_submodel.delay(step_input).get()
        assert step_result["results"][-1]["approved"] is True
        step_result = subsequent_submodel.delay(step_result).get()

        persistence.persist_step(step_result)

        simulation.refresh_from_db()
        assert simulation.current_step == step_no
        assert (
            SimulationLogEntry.objects.filter(simulation=simulation).count() == step_no
        )
        log_entry = SimulationLogEntry.objects.get(
            simulation=simulation, step_no=step_no
        )
        assert log_entry.submodels.count() == len(step_result["results"])


@pytest.mark.django_db
def test_simulation_flow_persists_advancing_valid_at(
    load_simulation, simulation_institution
):
    simulation = load_simulation(
        "complete/legislative_simulation.json", simulation_id=1
    )
    cabinet = simulation_institution(simulation, InstitutionBranch.EXECUTIVE)
    simulation.user_settings.legislative_path_probability = 1.0
    cabinet.ministers.all().update(
        personal_opinion=1, appointing_group_opinion=1, supporting_group_opinion=1
    )
    simulation.office_retention_sensitivity = 25.0
    simulation.save(update_fields=["office_retention_sensitivity"])
    simulation.user_settings.abstention_threshold = 0.0
    simulation.user_settings.save(
        update_fields=["abstention_threshold", "legislative_path_probability"]
    )

    anchor_iso = "2024-06-01T00:00:00Z"
    with patch("simulator.tasks.chain", spec=Task) as chain_mock:
        run_simulation.delay(
            "test-channel", simulation.id, step_count=3, data={"validAt": anchor_iso}
        )

    step_inputs = [
        call_obj.args[0].args[0]
        for call_obj in chain_mock.call_args_list
        if call_obj.args and hasattr(call_obj.args[0], "args")
    ]
    persistence = get_simulation_persistence()
    for step_input in step_inputs:
        step_result = executive_submodel.delay(step_input).get()
        step_result = subsequent_submodel.delay(step_result).get()
        persistence.persist_step(step_result)

    anchor = datetime(2024, 6, 1, 0, 0, tzinfo=UTC)
    logged_timestamps = list(
        SimulationLogEntry.objects.filter(simulation=simulation)
        .order_by("step_no")
        .values_list("valid_at", flat=True)
    )
    assert logged_timestamps == [
        anchor,
        anchor + settings.STEP_TIME_DELTA,
        anchor + 2 * settings.STEP_TIME_DELTA,
    ]
