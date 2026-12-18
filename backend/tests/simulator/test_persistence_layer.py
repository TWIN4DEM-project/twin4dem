from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from common.dto import (
    ExecutiveSubmodelResult,
    SimulationStepResult,
    SubmodelType as DtoSubmodelType,
    VbarSubmodelResult,
)
from common.models import (
    PathSubmodelInfo,
    SimulationLogEntry,
    SimulationStep,
    SimulationSubmodelLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)
from simulator.persistence import DjangoSimulationPersistence

STEP_TS = datetime(2024, 5, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def persistence():
    return DjangoSimulationPersistence()


@pytest.fixture
def cabinet_result(aggrandisement_path):
    def _make(approved=True, votes=None):
        return ExecutiveSubmodelResult(
            approved=approved,
            votes=votes or {"1": 1, "2": 0},
            type=DtoSubmodelType.Cabinet,
            path=aggrandisement_path,
        )

    return _make


@pytest.fixture
def vbar_result():
    def _make(result_type=DtoSubmodelType.Court, approved=False, votes=None, vbar=0.6):
        return VbarSubmodelResult(
            approved=approved,
            votes=votes or {"1": 1, "2": 0},
            vbar=vbar,
            type=result_type,
        )

    return _make


@pytest.fixture
def step_factory(simulation):
    def _make(step_no=1, simulation_timestamp=STEP_TS):
        return SimulationStep.objects.create(
            simulation=simulation,
            step_no=step_no,
            simulation_timestamp=simulation_timestamp,
        )

    return _make


@pytest.fixture
def step_result_factory(simulation):
    def _make(step_no=1, results=None):
        return SimulationStepResult(
            step_no=step_no,
            simulation_id=simulation.id,
            results=results or [],
        )

    return _make


@pytest.mark.django_db
def test_persist_step_requires_results(persistence, step_factory, step_result_factory):
    step_factory(step_no=1)
    step_result = step_result_factory(step_no=1, results=[])

    with pytest.raises(ValueError, match="no submodel results"):
        persistence.persist_step(step_result)

    assert SimulationLogEntry.objects.count() == 0
    assert SimulationSubmodelLogEntry.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "final_type,expected_last_type",
    [
        (DtoSubmodelType.Court, SubmodelType.JUDICIARY),
        (DtoSubmodelType.Parliament, SubmodelType.LEGISLATIVE),
    ],
)
@pytest.mark.parametrize(
    "aggrandisement_path",
    ["decree", "legislative act"],
    indirect=True,
)
def test_persist_step_creates_log_and_submodels(
    persistence,
    simulation,
    cabinet_result,
    vbar_result,
    step_factory,
    step_result_factory,
    final_type,
    expected_last_type,
    aggrandisement_path,
):
    step = step_factory(step_no=3)
    results = [
        cabinet_result(approved=True, votes={"1": 1, "2": 1}),
        vbar_result(result_type=final_type, approved=False, vbar=0.25),
    ]
    step_result = step_result_factory(step_no=3, results=results)

    persistence.persist_step(step_result)

    simulation.refresh_from_db()
    assert simulation.current_step == 3
    log_entry = SimulationLogEntry.objects.get(step=step)
    assert log_entry.approved is False
    assert log_entry.last_decision_type == expected_last_type
    assert log_entry.aggrandisement_path == aggrandisement_path
    assert log_entry.created_at is not None

    submodels = {entry.submodel_type: entry for entry in log_entry.submodels.all()}
    cabinet_entry = submodels[SubmodelType.EXECUTIVE]
    assert cabinet_entry.approved is True
    assert cabinet_entry.created_at is not None
    assert isinstance(cabinet_entry.additional_info, PathSubmodelInfo)
    assert cabinet_entry.additional_info.path == aggrandisement_path
    assert cabinet_entry.additional_info.votes == {"1": 1, "2": 1}

    final_entry = submodels[expected_last_type]
    assert final_entry.approved is False
    assert final_entry.created_at is not None
    assert isinstance(final_entry.additional_info, VbarSubmodelInfo)
    assert final_entry.additional_info.vbar == 0.25


@pytest.mark.django_db
@pytest.mark.parametrize("aggrandisement_path", [None], indirect=True)
def test_persist_step_cabinet_without_path_uses_path_info(
    persistence,
    simulation,
    cabinet_result,
    vbar_result,
    step_factory,
    step_result_factory,
):
    step = step_factory(step_no=2)
    results = [
        cabinet_result(approved=False, votes={"1": 1, "2": 0}),
        vbar_result(result_type=DtoSubmodelType.Court, approved=True, vbar=0.75),
    ]
    step_result = step_result_factory(step_no=2, results=results)

    persistence.persist_step(step_result)

    log_entry = SimulationLogEntry.objects.get(step=step)
    assert log_entry.aggrandisement_path is None

    cabinet_entry = log_entry.submodels.get(submodel_type=SubmodelType.EXECUTIVE)
    assert isinstance(cabinet_entry.additional_info, PathSubmodelInfo)
    assert cabinet_entry.additional_info.path is None

    final_entry = log_entry.submodels.get(submodel_type=SubmodelType.JUDICIARY)
    assert isinstance(final_entry.additional_info, VbarSubmodelInfo)
    assert final_entry.additional_info.vbar == 0.75


@pytest.mark.django_db
def test_persist_step_requires_cabinet_result(
    persistence, vbar_result, step_factory, step_result_factory
):
    step_factory(step_no=1)
    results = [vbar_result(result_type=DtoSubmodelType.Parliament, approved=True)]
    step_result = step_result_factory(step_no=1, results=results)

    with pytest.raises(ValueError, match="no cabinet result"):
        persistence.persist_step(step_result)

    assert SimulationLogEntry.objects.count() == 0
    assert SimulationSubmodelLogEntry.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("step_count", [1, 2, 10])
def test_persist_can_perform_step_returns_true_when_simulation_exists(
    persistence, simulation, step_count
):
    assert persistence.can_perform_step(simulation.id, step_count)


@pytest.mark.django_db
def test_persist_can_perform_step_returns_false_when_simulation_missing(persistence):
    assert not persistence.can_perform_step(999999, 1)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "current_step,requested,expected",
    [(0, 1, True), (0, 2, True), (1, 1, True), (2, 1, False), (1, 2, False)],
)
def test_persist_can_perform_step_respects_step_count_bound(
    persistence, simulation, current_step, requested, expected
):
    simulation.step_count = 2
    simulation.current_step = current_step
    simulation.save(update_fields=["step_count", "current_step"])

    assert persistence.can_perform_step(simulation.id, requested) is expected


@pytest.mark.django_db
@pytest.mark.parametrize("bad_count", [0, -1])
def test_persist_can_perform_step_rejects_non_positive_step_count(
    persistence, simulation, bad_count
):
    assert not persistence.can_perform_step(simulation.id, bad_count)


@pytest.mark.parametrize("payload", [42, ["not-a-model"]], ids=["int", "list"])
def test_coerce_input_arg_rejects_unsupported_payload_types(payload):
    with pytest.raises(ValueError, match="Unsupported step payload type"):
        DjangoSimulationPersistence._coerce_input_arg(payload)


def test_build_submodel_info_rejects_unknown_result_types():
    with pytest.raises(ValueError, match="no path or vbar to persist"):
        DjangoSimulationPersistence._build_submodel_info(
            SimpleNamespace(type="bogus", votes={}, vbar=0.5)
        )


def test_simulation_step_result_omits_valid_at_when_dumped(step_result_factory):
    step_result = step_result_factory(step_no=1)

    dumped = step_result.model_dump(mode="json", by_alias=True)

    assert "validAt" not in dumped


@pytest.mark.django_db
@pytest.mark.parametrize("aggrandisement_path", ["decree"], indirect=True)
def test_persist_step_accepts_camel_case_dict_payload(
    persistence,
    simulation,
    cabinet_result,
    step_factory,
    step_result_factory,
):
    step = step_factory(step_no=1)
    payload = step_result_factory(step_no=1, results=[cabinet_result()]).model_dump(
        mode="json", by_alias=True
    )

    persistence.persist_step(payload)

    assert SimulationLogEntry.objects.filter(step=step).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("aggrandisement_path", ["decree"], indirect=True)
def test_persist_step_raises_when_simulation_step_missing(
    persistence,
    simulation,
    cabinet_result,
    step_result_factory,
):
    step_result = step_result_factory(step_no=1, results=[cabinet_result()])

    with pytest.raises(SimulationStep.DoesNotExist):
        persistence.persist_step(step_result)

    simulation.refresh_from_db()
    assert simulation.current_step == 0
    assert SimulationLogEntry.objects.count() == 0
