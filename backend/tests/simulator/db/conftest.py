from datetime import UTC, datetime

import pytest

from common.models import (
    PathSubmodelInfo,
    Simulation,
    SimulationLogEntry,
    SimulationStep,
    SimulationSubmodelLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)

# world.json: country 1; pk 42 is free for ad-hoc simulations
TEST_SIMULATION_ID = 42
COUNTRY_ID = 1
DEFAULT_STEP_TS = datetime(2022, 1, 1, tzinfo=UTC)


@pytest.fixture
def world_simulation(test_settings) -> Simulation:
    return Simulation.objects.create(
        pk=TEST_SIMULATION_ID,
        user_settings=test_settings,
        country_id=COUNTRY_ID,
        timeline=test_settings.timelines.get(),
    )


@pytest.fixture
def step_factory(world_simulation):
    def _make(
        step_no: int = 1,
        simulation_timestamp: datetime = DEFAULT_STEP_TS,
    ) -> SimulationStep:
        return SimulationStep.objects.create(
            simulation=world_simulation,
            step_no=step_no,
            simulation_timestamp=simulation_timestamp,
        )

    return _make


@pytest.fixture
def votes(request) -> dict[str, int]:
    return getattr(request, "param", {"-1": 1, "-2": 0})


@pytest.fixture
def submodel_type(request) -> SubmodelType:
    return SubmodelType(getattr(request, "param", SubmodelType.EXECUTIVE))


@pytest.fixture
def previous_votes(
    step_factory, submodel_type, aggrandisement_path, votes
) -> dict[str, int]:
    step = step_factory(step_no=1, simulation_timestamp=DEFAULT_STEP_TS)
    log_entry = SimulationLogEntry.objects.create(
        step=step,
        approved=True,
        last_decision_type=submodel_type,
        aggrandisement_path=aggrandisement_path,
    )
    info = (
        PathSubmodelInfo(path=aggrandisement_path, votes=votes)
        if submodel_type == SubmodelType.EXECUTIVE
        else VbarSubmodelInfo(vbar=0.5, votes=votes)
    )
    SimulationSubmodelLogEntry.objects.create(
        log_entry=log_entry,
        submodel_type=submodel_type,
        approved=True,
        additional_info=info,
    )
    return votes
