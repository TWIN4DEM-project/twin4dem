from datetime import UTC, datetime, timedelta

import pytest
from django.core.exceptions import ValidationError

from common.models import Simulation, SimulationStep

BASE_TS = datetime(2024, 3, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def second_simulation(test_settings, france, default_timeline) -> Simulation:
    return Simulation.objects.create(
        user_settings=test_settings, country=france, timeline=default_timeline
    )


@pytest.mark.django_db
def test_simulation_step_auto_increments_from_one(french_simulation):
    first = SimulationStep.objects.create(
        simulation=french_simulation, simulation_timestamp=BASE_TS
    )
    second = SimulationStep.objects.create(
        simulation=french_simulation,
        simulation_timestamp=BASE_TS + timedelta(days=1),
    )

    assert [first.step_no, second.step_no] == [1, 2]


@pytest.mark.django_db
def test_simulation_step_auto_increment_is_scoped_per_simulation(
    french_simulation, second_simulation
):
    SimulationStep.objects.create(
        simulation=french_simulation, simulation_timestamp=BASE_TS
    )
    other_first = SimulationStep.objects.create(
        simulation=second_simulation, simulation_timestamp=BASE_TS
    )

    assert other_first.step_no == 1


@pytest.mark.django_db
def test_simulation_step_auto_increment_follows_explicit_step_no(french_simulation):
    explicit = SimulationStep.objects.create(
        simulation=french_simulation, step_no=5, simulation_timestamp=BASE_TS
    )
    auto_next = SimulationStep.objects.create(
        simulation=french_simulation,
        simulation_timestamp=BASE_TS + timedelta(days=1),
    )

    assert [explicit.step_no, auto_next.step_no] == [5, 6]


@pytest.mark.django_db
def test_simulation_step_rejects_duplicate_step_no_for_simulation(french_simulation):
    SimulationStep.objects.create(
        simulation=french_simulation, step_no=1, simulation_timestamp=BASE_TS
    )

    with pytest.raises(ValidationError):
        SimulationStep.objects.create(
            simulation=french_simulation, step_no=1, simulation_timestamp=BASE_TS
        )


@pytest.mark.django_db
def test_simulation_step_rejects_zero_step_no(french_simulation):
    with pytest.raises(ValidationError) as err_proxy:
        SimulationStep.objects.create(
            simulation=french_simulation, step_no=0, simulation_timestamp=BASE_TS
        )

    assert "step_no" in err_proxy.value.message_dict


@pytest.mark.django_db
def test_simulation_step_requires_simulation_timestamp(french_simulation):
    with pytest.raises(ValidationError) as err_proxy:
        SimulationStep.objects.create(simulation=french_simulation)

    assert "simulation_timestamp" in err_proxy.value.message_dict


@pytest.mark.django_db
def test_simulation_step_populates_created_at(french_simulation):
    before = datetime.now(UTC)

    step = SimulationStep.objects.create(
        simulation=french_simulation, simulation_timestamp=BASE_TS
    )

    assert before <= step.created_at <= datetime.now(UTC)


@pytest.mark.django_db
def test_deleting_simulation_cascades_to_steps(french_simulation):
    SimulationStep.objects.create(
        simulation=french_simulation, simulation_timestamp=BASE_TS
    )

    french_simulation.delete()

    assert not SimulationStep.objects.exists()


@pytest.mark.django_db
def test_simulation_step_string_representation(french_simulation):
    step = SimulationStep.objects.create(
        simulation=french_simulation, step_no=3, simulation_timestamp=BASE_TS
    )

    assert str(step) == f"SimulationStep(simulation={french_simulation.id}, step=3)"
