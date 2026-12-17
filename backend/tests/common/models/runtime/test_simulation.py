from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db.models import RestrictedError
from django.utils import timezone

from common.models import (
    Country,
    Institution,
    Simulation,
    UserSettings,
)


@pytest.fixture
def other_settings(test_settings) -> UserSettings:
    return UserSettings.objects.create(user=test_settings.user, label="other world")


@pytest.mark.django_db
def test_create_simulation(test_settings, french_simulation):
    assert french_simulation.status == Simulation.Status.NEW
    assert french_simulation.current_step == 0
    assert french_simulation.created_at is not None
    assert french_simulation.updated_at is not None
    assert french_simulation in test_settings.simulations.all()


@pytest.mark.django_db
def test_simulation_start_date_defaults_to_today_date(
    test_settings, france, default_timeline
):
    before = timezone.localdate()

    simulation = Simulation.objects.create(
        user_settings=test_settings, country=france, timeline=default_timeline
    )

    assert type(simulation.simulation_start_date) is date
    assert before <= simulation.simulation_start_date <= timezone.localdate()


@pytest.mark.django_db
def test_simulation_optional_fields_default_to_none(
    test_settings, france, default_timeline
):
    simulation = Simulation.objects.create(
        user_settings=test_settings, country=france, timeline=default_timeline
    )

    assert simulation.timestamp_generator is None
    assert simulation.step_count is None


@pytest.mark.django_db
def test_simulation_persists_timestamp_generator_and_step_count(
    test_settings, france, default_timeline
):
    simulation = Simulation.objects.create(
        user_settings=test_settings,
        country=france,
        timeline=default_timeline,
        timestamp_generator="simulator.timestamps.FixedDeltaTimestampGenerator",
        step_count=10,
    )
    simulation.refresh_from_db()

    assert (
        simulation.timestamp_generator
        == "simulator.timestamps.FixedDeltaTimestampGenerator"
    )
    assert simulation.step_count == 10


@pytest.mark.django_db
def test_simulation_rejects_non_positive_step_count(french_simulation):
    french_simulation.step_count = 0

    with pytest.raises(ValidationError) as err_proxy:
        french_simulation.full_clean()

    assert "step_count" in err_proxy.value.message_dict


@pytest.mark.django_db
def test_country_must_belong_to_settings(french_simulation, other_settings):
    french_simulation.country = Country.objects.create(
        user_settings=other_settings, name="France"
    )

    with pytest.raises(ValidationError) as err_proxy:
        french_simulation.full_clean()

    assert err_proxy.value.message_dict == {
        "country": ["The country must belong to the user settings."]
    }


@pytest.mark.django_db
def test_timeline_must_belong_to_settings(french_simulation, other_settings):
    french_simulation.timeline = other_settings.timelines.get()

    with pytest.raises(ValidationError) as err_proxy:
        french_simulation.full_clean()

    assert err_proxy.value.message_dict == {
        "timeline": ["The timeline must belong to the user settings."]
    }


@pytest.mark.django_db
def test_simulated_timeline_cannot_be_deleted(french_simulation, default_timeline):
    with pytest.raises(RestrictedError):
        default_timeline.delete()


@pytest.mark.django_db
def test_deleting_settings_deletes_simulations(test_settings, french_simulation):
    test_settings.delete()

    assert not Simulation.objects.exists()
    assert not Institution.objects.exists()


def test_simulation_with_a_matching_context_passes_clean(french_simulation):
    french_simulation.clean()


def test_simulation_without_user_settings_skips_context_ownership_check():
    simulation = Simulation()

    simulation.clean()
