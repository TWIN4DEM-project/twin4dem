from datetime import UTC, date, datetime, time
from unittest.mock import call, patch

import pytest
from celery import Task
from django.conf import settings
from pydantic import ValidationError

from common.dto import SimulationStepResult
from common.models import ExecutiveAggrandisementAssessment, SimulationStep
from simulator.tasks import decide_and_dispatch, executive_submodel, run_simulation

TEST_CHANNEL = "test-channel"


@pytest.fixture
def chain_mock():
    with patch("simulator.tasks.chain", spec=Task) as mock:
        yield mock


@pytest.mark.parametrize("current_step,step_count", [(1, 1), (3, 2), (7, 5)])
def test_run_n_simulations_creates_steps_and_expected_chains(
    simulation, chain_mock, current_step, step_count
):
    simulation.current_step = current_step
    simulation.save()
    base_ts = datetime.combine(simulation.simulation_start_date, time.min, tzinfo=UTC)
    expected_calls = []
    expected_timestamps = []
    for offset in range(step_count):
        next_step = simulation.current_step + offset + 1
        step_ts = base_ts + (next_step - 1) * settings.STEP_TIME_DELTA
        expected_timestamps.append(step_ts)
        step_input = SimulationStepResult(
            step_no=next_step,
            simulation_id=simulation.id,
            simulation_timestamp=step_ts,
            results=[],
        ).model_dump(mode="json", by_alias=True)
        expected_calls.append(
            call(executive_submodel.s(step_input), decide_and_dispatch.s(TEST_CHANNEL))
        )
    expected_calls.append(call(*([chain_mock.return_value] * step_count)))

    run_simulation.delay(TEST_CHANNEL, simulation.id, step_count)

    assert chain_mock.call_args_list == expected_calls
    persisted = list(
        SimulationStep.objects.filter(simulation=simulation)
        .order_by("step_no")
        .values_list("simulation_timestamp", flat=True)
    )
    assert persisted == expected_timestamps


def test_run_simulation_records_start_date_and_step_timestamp_on_step_one(
    simulation, chain_mock
):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])
    target_iso = "2020-03-15T10:00:00Z"

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"action": "step", "validAt": target_iso}
    )

    simulation.refresh_from_db()
    step = SimulationStep.objects.get(simulation=simulation, step_no=1)
    assert simulation.simulation_start_date == date(2020, 3, 15)
    assert step.simulation_timestamp == datetime(2020, 3, 15, 10, 0, tzinfo=UTC)


def test_run_simulation_records_snake_case_valid_at_on_step_one(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"valid_at": "2020-03-15T10:00:00Z"}
    )

    simulation.refresh_from_db()
    step = SimulationStep.objects.get(simulation=simulation, step_no=1)
    assert simulation.simulation_start_date == date(2020, 3, 15)
    assert step.simulation_timestamp == datetime(2020, 3, 15, 10, 0, tzinfo=UTC)


def test_run_simulation_normalizes_naive_valid_at_to_utc(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"validAt": "2020-03-15T10:00:00"}
    )

    step = SimulationStep.objects.get(simulation=simulation, step_no=1)
    assert step.simulation_timestamp == datetime(2020, 3, 15, 10, 0, tzinfo=UTC)


def test_run_simulation_multi_step_advances_from_step_one_valid_at(
    simulation, chain_mock
):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 2, data={"validAt": "2020-03-15T10:00:00Z"}
    )

    timestamps = list(
        SimulationStep.objects.filter(simulation=simulation)
        .order_by("step_no")
        .values_list("simulation_timestamp", flat=True)
    )
    anchor = datetime(2020, 3, 15, 10, 0, tzinfo=UTC)
    assert timestamps == [anchor, anchor + settings.STEP_TIME_DELTA]


@pytest.mark.parametrize("data", [None, {"action": "step"}])
def test_run_simulation_falls_back_to_start_date_when_omitted(
    simulation, chain_mock, data
):
    simulation.current_step = 0
    simulation.simulation_start_date = date(2021, 7, 1)
    simulation.save(update_fields=["current_step", "simulation_start_date"])

    run_simulation.delay(TEST_CHANNEL, simulation.id, 1, data=data)

    simulation.refresh_from_db()
    step = SimulationStep.objects.get(simulation=simulation, step_no=1)
    assert simulation.simulation_start_date == date(2021, 7, 1)
    assert step.simulation_timestamp == datetime(2021, 7, 1, 0, 0, tzinfo=UTC)


def test_run_simulation_ignores_valid_at_after_step_one(simulation, chain_mock):
    first_ts = datetime(2021, 7, 1, 8, 0, tzinfo=UTC)
    simulation.current_step = 1
    simulation.simulation_start_date = date(2021, 7, 1)
    simulation.save(update_fields=["current_step", "simulation_start_date"])
    SimulationStep.objects.create(
        simulation=simulation, step_no=1, simulation_timestamp=first_ts
    )

    run_simulation.delay(
        TEST_CHANNEL,
        simulation.id,
        1,
        data={"action": "step", "validAt": "2099-01-01T00:00:00Z"},
    )

    simulation.refresh_from_db()
    step_two = SimulationStep.objects.get(simulation=simulation, step_no=2)
    assert simulation.simulation_start_date == date(2021, 7, 1)
    assert step_two.simulation_timestamp == first_ts + settings.STEP_TIME_DELTA


def test_run_simulation_reuses_existing_simulation_step(simulation, chain_mock):
    existing_ts = datetime(2022, 2, 2, 12, 0, tzinfo=UTC)
    SimulationStep.objects.create(
        simulation=simulation, step_no=1, simulation_timestamp=existing_ts
    )

    run_simulation.delay(TEST_CHANNEL, simulation.id, 1)

    step = SimulationStep.objects.get(simulation=simulation, step_no=1)
    assert step.simulation_timestamp == existing_ts


def test_run_simulation_rejects_invalid_valid_at(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    with pytest.raises(ValidationError):
        run_simulation.delay(
            TEST_CHANNEL, simulation.id, 1, data={"validAt": "not-a-timestamp"}
        )

    assert not SimulationStep.objects.filter(simulation=simulation).exists()


def test_run_simulation_respects_step_count_cap(simulation, chain_mock):
    simulation.current_step = 1
    simulation.step_count = 2
    simulation.save(update_fields=["current_step", "step_count"])

    run_simulation.delay(TEST_CHANNEL, simulation.id, 5)

    steps = list(
        SimulationStep.objects.filter(simulation=simulation).values_list(
            "step_no", flat=True
        )
    )
    assert steps == [2]


def test_run_simulation_preserves_start_date_when_step_one_exists(
    simulation, chain_mock
):
    simulation.current_step = 0
    simulation.simulation_start_date = date(2020, 1, 1)
    simulation.save(update_fields=["current_step", "simulation_start_date"])
    SimulationStep.objects.create(
        simulation=simulation,
        step_no=1,
        simulation_timestamp=datetime(2020, 1, 1, 0, 0, tzinfo=UTC),
    )

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"validAt": "2099-05-05T00:00:00Z"}
    )

    simulation.refresh_from_db()
    assert simulation.simulation_start_date == date(2020, 1, 1)


def test_run_simulation_uses_ea_assessment_timestamp_generator(simulation, chain_mock):
    simulation.timestamp_generator = (
        "simulator.timestamps.EaAssessmentTimestampGenerator"
    )
    simulation.step_count = 1
    simulation.save(update_fields=["timestamp_generator", "step_count"])
    ea_ts = datetime(2020, 3, 24, 0, 0, tzinfo=UTC)
    step = SimulationStep.objects.create(
        simulation=simulation, step_no=1, simulation_timestamp=ea_ts
    )
    ExecutiveAggrandisementAssessment.objects.create(
        step=step,
        source_id="JORFTEXT000041746313",
        title="LOI",
        publication_date=date(2020, 3, 24),
        act_type="LOI",
        norm_score=1.0,
        source_system="wp3",
        record_updated_at=ea_ts,
    )

    run_simulation.delay(TEST_CHANNEL, simulation.id, 1)

    assert chain_mock.call_count == 2


def test_run_simulation_skips_execution_when_step_count_exhausted(
    simulation, chain_mock
):
    simulation.current_step = 2
    simulation.step_count = 2
    simulation.save(update_fields=["current_step", "step_count"])

    run_simulation.delay(TEST_CHANNEL, simulation.id, 1)

    assert chain_mock.call_count == 0
    assert not SimulationStep.objects.filter(simulation=simulation).exists()
