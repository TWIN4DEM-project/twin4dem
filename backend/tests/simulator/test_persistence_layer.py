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
    SimulationSubmodelLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
    AggrandisementBatch,
    AggrandisementUnit,
)
from simulator.persistence import DjangoSimulationPersistence


START_DATE = datetime(2024, 2, 16, 1, 4, 5, 1)
END_DATE = datetime(2026, 1, 31, 10, 14, 15, 129)
STEP_VALID_AT = datetime(2024, 5, 1, 12, 0, tzinfo=UTC)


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
def step_result_factory(simulation):
    def _make(step_no=1, results=None, valid_at=None):
        return SimulationStepResult(
            step_no=step_no,
            simulation_id=simulation.id,
            valid_at=valid_at,
            results=results or [],
        )

    return _make


@pytest.fixture
def aggrandisement_batch(simulation):
    return AggrandisementBatch.objects.create(
        start_date=START_DATE,
        end_date=END_DATE,
        simulation=simulation,
    )


@pytest.fixture
def aggrandisement_unit(request, aggrandisement_batch):
    return AggrandisementUnit.objects.create(
        batch=aggrandisement_batch, step_no=getattr(request, "param", 1)
    )


@pytest.mark.django_db
def test_persist_step_requires_results(persistence, step_result_factory):
    step_result = step_result_factory(results=[])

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
    step_result_factory,
    final_type,
    expected_last_type,
    aggrandisement_path,
):
    results = [
        cabinet_result(approved=True, votes={"1": 1, "2": 1}),
        vbar_result(result_type=final_type, approved=False, vbar=0.25),
    ]
    step_result = step_result_factory(step_no=3, results=results)

    persistence.persist_step(step_result)

    simulation.refresh_from_db()
    assert simulation.current_step == 3
    log_entry = SimulationLogEntry.objects.get(simulation=simulation, step_no=3)
    assert log_entry.approved is False
    assert log_entry.last_decision_type == expected_last_type
    assert log_entry.aggrandisement_path == aggrandisement_path

    submodels = {entry.submodel_type: entry for entry in log_entry.submodels.all()}
    cabinet_entry = submodels[SubmodelType.EXECUTIVE]
    assert cabinet_entry.approved is True
    assert isinstance(cabinet_entry.additional_info, PathSubmodelInfo)
    assert cabinet_entry.additional_info.path == aggrandisement_path
    assert cabinet_entry.additional_info.votes == {"1": 1, "2": 1}

    final_entry = submodels[expected_last_type]
    assert final_entry.approved is False
    assert isinstance(final_entry.additional_info, VbarSubmodelInfo)
    assert final_entry.additional_info.vbar == 0.25


@pytest.mark.django_db
@pytest.mark.parametrize("aggrandisement_path", [None], indirect=True)
def test_persist_step_cabinet_without_path_uses_path_info(
    persistence,
    simulation,
    cabinet_result,
    vbar_result,
    step_result_factory,
):
    results = [
        cabinet_result(approved=False, votes={"1": 1, "2": 0}),
        vbar_result(result_type=DtoSubmodelType.Court, approved=True, vbar=0.75),
    ]
    step_result = step_result_factory(step_no=2, results=results)

    persistence.persist_step(step_result)

    log_entry = SimulationLogEntry.objects.get(simulation=simulation, step_no=2)
    assert log_entry.aggrandisement_path is None

    cabinet_entry = log_entry.submodels.get(submodel_type=SubmodelType.EXECUTIVE)
    assert isinstance(cabinet_entry.additional_info, PathSubmodelInfo)
    assert cabinet_entry.additional_info.path is None

    final_entry = log_entry.submodels.get(submodel_type=SubmodelType.JUDICIARY)
    assert isinstance(final_entry.additional_info, VbarSubmodelInfo)
    assert final_entry.additional_info.vbar == 0.75


@pytest.mark.django_db
def test_persist_step_requires_cabinet_result(
    persistence, vbar_result, step_result_factory
):
    results = [vbar_result(result_type=DtoSubmodelType.Parliament, approved=True)]
    step_result = step_result_factory(step_no=1, results=results)

    with pytest.raises(ValueError, match="no cabinet result"):
        persistence.persist_step(step_result)

    assert SimulationLogEntry.objects.count() == 0
    assert SimulationSubmodelLogEntry.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("step_count", [1, 2, 10])
def test_persist_can_perform_step_returns_true_without_agg_batch(
    persistence, simulation, step_count
):
    assert persistence.can_perform_step(simulation.id, step_count)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "step_count,aggrandisement_unit,expected",
    [(2, 1, False), (1, 1, True), (1, 2, True)],
    indirect=["aggrandisement_unit"],
)
def test_persist_can_perform_step_stops_on_max_au_step(
    persistence, simulation, aggrandisement_unit, step_count, expected
):
    assert persistence.can_perform_step(simulation.id, step_count) == expected


@pytest.mark.parametrize("payload", [42, ["not-a-model"]], ids=["int", "list"])
def test_coerce_input_arg_rejects_unsupported_payload_types(payload):
    with pytest.raises(ValueError, match="Unsupported step payload type"):
        DjangoSimulationPersistence._coerce_input_arg(payload)


def test_build_submodel_info_rejects_unknown_result_types():
    with pytest.raises(ValueError, match="no path or vbar to persist"):
        DjangoSimulationPersistence._build_submodel_info(
            SimpleNamespace(type="bogus", votes={}, vbar=0.5)
        )


def test_simulation_step_result_serializes_valid_at_as_camel_case(
    step_result_factory,
):
    step_result = step_result_factory(step_no=1, valid_at=STEP_VALID_AT)

    dumped = step_result.model_dump(mode="json", by_alias=True)

    assert dumped["validAt"] == "2024-05-01T12:00:00Z"


@pytest.mark.django_db
@pytest.mark.parametrize("aggrandisement_path", ["decree"], indirect=True)
def test_persist_step_stores_valid_at(
    persistence,
    simulation,
    cabinet_result,
    step_result_factory,
):
    step_result = step_result_factory(
        step_no=1, results=[cabinet_result()], valid_at=STEP_VALID_AT
    )

    persistence.persist_step(step_result)

    log_entry = SimulationLogEntry.objects.get(simulation=simulation, step_no=1)
    assert log_entry.valid_at == STEP_VALID_AT


@pytest.mark.django_db
@pytest.mark.parametrize("aggrandisement_path", ["decree"], indirect=True)
def test_persist_step_allows_omitted_valid_at(
    persistence,
    simulation,
    cabinet_result,
    step_result_factory,
):
    step_result = step_result_factory(step_no=1, results=[cabinet_result()])

    persistence.persist_step(step_result)

    log_entry = SimulationLogEntry.objects.get(simulation=simulation, step_no=1)
    assert log_entry.valid_at is None
