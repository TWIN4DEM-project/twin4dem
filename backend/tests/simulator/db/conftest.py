import pytest

from common.models import (
    PathSubmodelInfo,
    Simulation,
    SimulationLogEntry,
    SimulationSubmodelLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)

# world.json: country 1; pk 42 is free for ad-hoc simulations
TEST_SIMULATION_ID = 42
COUNTRY_ID = 1


@pytest.fixture
def world_simulation(test_settings) -> Simulation:
    return Simulation.objects.create(
        pk=TEST_SIMULATION_ID,
        user_settings=test_settings,
        country_id=COUNTRY_ID,
        timeline=test_settings.timelines.get(),
    )


@pytest.fixture
def votes(request) -> dict[str, int]:
    return getattr(request, "param", {"-1": 1, "-2": 0})


@pytest.fixture
def submodel_type(request) -> SubmodelType:
    return SubmodelType(getattr(request, "param", SubmodelType.EXECUTIVE))


@pytest.fixture
def previous_votes(world_simulation, submodel_type, aggrandisement_path, votes):
    log_entry = SimulationLogEntry.objects.create(
        simulation=world_simulation,
        approved=True,
        step_no=1,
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
