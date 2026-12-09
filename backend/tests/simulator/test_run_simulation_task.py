from datetime import UTC, datetime
from unittest.mock import patch, call

import pytest
from celery import Task
from django.conf import settings
from pydantic import ValidationError

from common.dto import SimulationStepResult
from simulator.tasks import run_simulation, executive_submodel, decide_and_dispatch


TEST_CHANNEL = "test-channel"


@pytest.fixture
def chain_mock():
    with patch("simulator.tasks.chain", spec=Task) as mock:
        yield mock


@pytest.mark.parametrize("current_step,step_count", [(1, 1), (3, 2), (7, 5)])
def test_run_n_simulations_creates_expected_chains(
    simulation, chain_mock, current_step, step_count
):
    simulation.current_step = current_step
    simulation.save()
    expected_calls = []
    for step_no in range(step_count):
        next_step = simulation.current_step + step_no + 1
        expected_ts = simulation.valid_at + (next_step - 1) * settings.STEP_TIME_DELTA
        step_input = SimulationStepResult(
            step_no=next_step,
            simulation_id=simulation.id,
            valid_at=expected_ts,
            results=[],
        ).model_dump(mode="json", by_alias=True)
        expected_calls.append(
            call(executive_submodel.s(step_input), decide_and_dispatch.s(TEST_CHANNEL))
        )
    expected_chain_calls = [chain_mock.return_value] * step_count
    expected_calls.append(call(*expected_chain_calls))

    run_simulation.delay(TEST_CHANNEL, simulation.id, step_count)

    assert chain_mock.call_args_list == expected_calls


def _dispatched_step_inputs(chain_mock) -> list[dict]:
    return [
        call_obj.args[0].args[0]
        for call_obj in chain_mock.call_args_list
        if call_obj.args and hasattr(call_obj.args[0], "args")
    ]


def test_run_simulation_records_valid_at_on_step_one(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])
    target_iso = "2020-03-15T10:00:00Z"

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"action": "step", "validAt": target_iso}
    )

    simulation.refresh_from_db()
    assert simulation.valid_at == datetime(2020, 3, 15, 10, 0, tzinfo=UTC)
    assert _dispatched_step_inputs(chain_mock)[0]["validAt"] == target_iso


def test_run_simulation_records_snake_case_valid_at_on_step_one(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"valid_at": "2020-03-15T10:00:00Z"}
    )

    simulation.refresh_from_db()
    assert simulation.valid_at == datetime(2020, 3, 15, 10, 0, tzinfo=UTC)


def test_run_simulation_normalizes_naive_valid_at_to_utc(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    run_simulation.delay(
        TEST_CHANNEL, simulation.id, 1, data={"validAt": "2020-03-15T10:00:00"}
    )

    simulation.refresh_from_db()
    assert simulation.valid_at == datetime(2020, 3, 15, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize("data", [None, {"action": "step"}])
def test_run_simulation_falls_back_to_existing_valid_at_when_omitted(
    simulation, chain_mock, data
):
    simulation.current_step = 0
    original = datetime(2021, 7, 1, 8, 0, tzinfo=UTC)
    simulation.valid_at = original
    simulation.save(update_fields=["current_step", "valid_at"])

    run_simulation.delay(TEST_CHANNEL, simulation.id, 1, data=data)

    simulation.refresh_from_db()
    assert simulation.valid_at == original
    assert _dispatched_step_inputs(chain_mock)[0]["validAt"] == "2021-07-01T08:00:00Z"


def test_run_simulation_ignores_valid_at_after_step_one(simulation, chain_mock):
    original = datetime(2021, 7, 1, 8, 0, tzinfo=UTC)
    simulation.current_step = 1
    simulation.valid_at = original
    simulation.save(update_fields=["current_step", "valid_at"])

    run_simulation.delay(
        TEST_CHANNEL,
        simulation.id,
        1,
        data={"action": "step", "validAt": "2099-01-01T00:00:00Z"},
    )

    simulation.refresh_from_db()
    assert simulation.valid_at == original
    expected = (original + settings.STEP_TIME_DELTA).isoformat().replace("+00:00", "Z")
    assert _dispatched_step_inputs(chain_mock)[0]["validAt"] == expected


def test_run_simulation_rejects_invalid_valid_at(simulation, chain_mock):
    simulation.current_step = 0
    simulation.save(update_fields=["current_step"])

    with pytest.raises(ValidationError):
        run_simulation.delay(
            TEST_CHANNEL, simulation.id, 1, data={"validAt": "not-a-timestamp"}
        )
