from datetime import UTC, datetime
from unittest.mock import MagicMock, call, patch

import pytest

from common.dto import ExecutiveSubmodelResult, SimulationStepResult, SubmodelType
from simulator.adapters import Adapter, AdapterFactory
from simulator.tasks import subsequent_submodel


@pytest.fixture
def submodel_mock(vbar_result):
    mock = MagicMock(name="submodel")
    mock.step = MagicMock(name="submodel.convert", return_value=vbar_result)
    return mock


@pytest.fixture
def adapter_mock(submodel_mock):
    mock = MagicMock(name="mock-adapter", spec=Adapter)
    mock.convert.return_value = submodel_mock
    return mock


@pytest.fixture(autouse=True)
def adapter_factory_mock(adapter_mock):
    mock = MagicMock(name="mock-adapter-factory", spec=AdapterFactory)
    mock.new_council_adapter.return_value = adapter_mock
    mock.new_parliament_adapter.return_value = adapter_mock
    with patch("simulator.tasks.get_adapter_factory", return_value=mock):
        yield mock


@pytest.fixture
def step_valid_at(request):
    return getattr(request, "param", None)


@pytest.fixture
def executive_step_output(simulation, approved, aggrandisement_path, step_valid_at):
    return SimulationStepResult(
        step_no=2,
        simulation_id=simulation.id,
        valid_at=step_valid_at,
        results=[
            ExecutiveSubmodelResult(
                approved=approved,
                votes={"-1": 1},
                type=SubmodelType.Cabinet,
                path=aggrandisement_path,
            )
        ],
    ).model_dump(mode="json", by_alias=True)


@pytest.mark.parametrize(
    "approved,aggrandisement_path", [(True, "decree")], indirect=True
)
@pytest.mark.parametrize(
    "step_valid_at",
    [None, datetime(2024, 5, 1, 12, 0, tzinfo=UTC)],
    indirect=True,
)
def test_decree_path_runs_council_submodel(
    executive_step_output, step_valid_at, adapter_factory_mock, adapter_mock
):
    subsequent_submodel.delay(executive_step_output).get()
    simulation_id = executive_step_output["simulationId"]
    step_no = executive_step_output["stepNo"]

    assert adapter_factory_mock.new_council_adapter.call_count == 1
    assert adapter_factory_mock.new_parliament_adapter.call_count == 0
    assert adapter_mock.convert.call_args_list == [
        call(simulation_id, step_no=step_no, valid_at=step_valid_at)
    ]


@pytest.mark.parametrize(
    "approved,aggrandisement_path", [(True, "legislative act")], indirect=True
)
@pytest.mark.parametrize(
    "step_valid_at",
    [None, datetime(2024, 5, 1, 12, 0, tzinfo=UTC)],
    indirect=True,
)
def test_legislative_path_runs_parliament_submodel(
    executive_step_output, step_valid_at, adapter_factory_mock, adapter_mock
):
    simulation_id = executive_step_output["simulationId"]
    step_no = executive_step_output["stepNo"]
    subsequent_submodel.delay(executive_step_output).get()

    assert adapter_factory_mock.new_council_adapter.call_count == 0
    assert adapter_factory_mock.new_parliament_adapter.call_count == 1
    assert adapter_mock.convert.call_args_list == [
        call(simulation_id, step_no=step_no, valid_at=step_valid_at)
    ]


@pytest.mark.parametrize("vbar_approved", [True, False], indirect=True)
@pytest.mark.parametrize(
    "approved,aggrandisement_path",
    [(True, "decree"), (True, "legislative act")],
    indirect=True,
)
def test_task_returns_expected_output(executive_submodel_output, vbar_result):
    expected = vbar_result.model_dump(mode="json", by_alias=True)
    actual = subsequent_submodel.delay(executive_submodel_output).get()

    assert len(actual["results"]) == 2
    assert actual["results"][-1] == expected
