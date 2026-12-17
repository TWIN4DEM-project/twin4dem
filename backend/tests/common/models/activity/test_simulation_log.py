from datetime import UTC, datetime

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from common.models import (
    PathSubmodelInfo,
    SimulationLogEntry,
    SimulationStep,
    SimulationSubmodelLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)

STEP_TS = datetime(2024, 5, 1, 12, 30, tzinfo=UTC)


@pytest.fixture
def simulation_step(log_simulation) -> SimulationStep:
    return SimulationStep.objects.create(
        simulation=log_simulation, step_no=1, simulation_timestamp=STEP_TS
    )


@pytest.mark.parametrize("approved", [True, False])
@pytest.mark.parametrize(
    "log_simulation_type",
    [SubmodelType.LEGISLATIVE, SubmodelType.JUDICIARY],
    indirect=True,
)
def test_simulation_log_unique_per_step(simulation_step, log_simulation_type, approved):
    SimulationLogEntry.objects.create(step=simulation_step, approved=approved)

    with pytest.raises(ValidationError) as err_proxy:
        SimulationLogEntry.objects.create(step=simulation_step, approved=approved)

    assert "step" in err_proxy.value.message_dict


@pytest.mark.parametrize(
    "log_simulation_type",
    [SubmodelType.LEGISLATIVE, SubmodelType.JUDICIARY],
    indirect=True,
)
def test_simulation_log_invalid_aggrandisement_path_raises_error(
    simulation_step, log_simulation_type
):
    with pytest.raises(ValidationError) as err_proxy:
        SimulationLogEntry.objects.create(
            step=simulation_step, approved=True, aggrandisement_path="abc"
        )

    assert (
        str(err_proxy.value.message_dict["aggrandisement_path"])
        == "[\"Value 'abc' is not a valid choice.\"]"
    )


def test_simulation_submodel_log_unique_submodel_type_per_log_entry(simulation_step):
    log = SimulationLogEntry.objects.create(step=simulation_step, approved=False)
    path_info = PathSubmodelInfo(votes={"1": 0}, path="decree")
    SimulationSubmodelLogEntry.objects.create(
        log_entry=log,
        submodel_type=SubmodelType.EXECUTIVE,
        approved=False,
        additional_info=path_info,
    )

    with pytest.raises(IntegrityError) as err_proxy:
        path_info.votes["1"] = 1
        SimulationSubmodelLogEntry.objects.create(
            log_entry=log,
            submodel_type=SubmodelType.EXECUTIVE,
            approved=True,
            additional_info=path_info,
        )

    assert (
        str(err_proxy.value)
        == "UNIQUE constraint failed: simulation_submodel_log.log_entry_id, simulation_submodel_log.submodel_type"
    )


@pytest.mark.parametrize(
    "additional_info",
    [
        PathSubmodelInfo(votes={"1": 0}, path="decree"),
        VbarSubmodelInfo(votes={"1": 1}, vbar=0.3),
    ],
)
def test_simulation_submodel_log_allows_both_path_and_vbar(
    simulation_step, additional_info
):
    log = SimulationLogEntry.objects.create(step=simulation_step, approved=False)
    submodel_log = SimulationSubmodelLogEntry.objects.create(
        log_entry=log,
        submodel_type=SubmodelType.EXECUTIVE,
        approved=False,
        additional_info=additional_info,
    )

    assert submodel_log.additional_info == additional_info


def test_simulation_log_populates_created_at_and_has_no_valid_at(simulation_step):
    before = datetime.now(UTC)

    log = SimulationLogEntry.objects.create(step=simulation_step, approved=True)

    assert before <= log.created_at <= datetime.now(UTC)
    assert not hasattr(log, "valid_at")


def test_simulation_submodel_log_populates_created_at(simulation_step):
    log = SimulationLogEntry.objects.create(step=simulation_step, approved=True)
    before = datetime.now(UTC)

    submodel_log = SimulationSubmodelLogEntry.objects.create(
        log_entry=log,
        submodel_type=SubmodelType.EXECUTIVE,
        approved=True,
        additional_info=PathSubmodelInfo(votes={"1": 1}, path="decree"),
    )

    assert before <= submodel_log.created_at <= datetime.now(UTC)
