from datetime import UTC, date, datetime
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db.models import RestrictedError

from common.models import (
    Country,
    FixedDeltaGeneratorKwargs,
    Institution,
    Simulation,
    UserSettings,
    default_simulation_start_date,
)


@pytest.fixture
def other_settings(test_settings) -> UserSettings:
    return UserSettings.objects.create(user=test_settings.user, label="other world")


@pytest.mark.parametrize(
    "today,expected",
    [
        (date(2026, 12, 17), date(2016, 12, 17)),
        (date(2024, 2, 29), date(2014, 2, 28)),
    ],
)
def test_default_simulation_start_date_returns_ten_years_ago_utc(today, expected):
    fake_now = datetime(today.year, today.month, today.day, 15, 30, tzinfo=UTC)
    with patch("common.models.runtime._defaults.datetime") as dt_mock:
        dt_mock.now.return_value = fake_now
        assert default_simulation_start_date() == expected


@pytest.mark.django_db
def test_create_simulation(test_settings, french_simulation):
    assert french_simulation.status == Simulation.Status.NEW
    assert french_simulation.current_step == 0
    assert french_simulation.created_at is not None
    assert french_simulation.updated_at is not None
    assert french_simulation in test_settings.simulations.all()


@pytest.mark.django_db
def test_simulation_start_date_defaults_to_ten_years_ago_utc(
    test_settings, france, default_timeline
):
    simulation = Simulation.objects.create(
        user_settings=test_settings, country=france, timeline=default_timeline
    )

    assert type(simulation.simulation_start_date) is date
    assert simulation.simulation_start_date == default_simulation_start_date()


@pytest.mark.django_db
def test_simulation_defaults_timestamp_generator_and_optional_fields(
    test_settings, france, default_timeline
):
    simulation = Simulation.objects.create(
        user_settings=test_settings, country=france, timeline=default_timeline
    )

    assert (
        simulation.timestamp_generator
        == "simulator.timestamps.FixedDeltaTimestampGenerator"
    )
    assert simulation.timestamp_generator_kwargs is None
    assert simulation.step_count is None


@pytest.mark.django_db
def test_simulation_persists_timestamp_generator_kwargs_and_step_count(
    test_settings, france, default_timeline
):
    simulation = Simulation.objects.create(
        user_settings=test_settings,
        country=france,
        timeline=default_timeline,
        timestamp_generator="simulator.timestamps.FixedDeltaTimestampGenerator",
        timestamp_generator_kwargs=FixedDeltaGeneratorKwargs(days=30),
        step_count=10,
    )
    simulation.full_clean()
    simulation.refresh_from_db()

    assert simulation.timestamp_generator_kwargs == FixedDeltaGeneratorKwargs(days=30)
    assert simulation.step_count == 10


@pytest.mark.django_db
def test_simulation_normalizes_empty_fixed_delta_kwargs(french_simulation):
    french_simulation.timestamp_generator_kwargs = {}

    french_simulation.full_clean()

    assert french_simulation.timestamp_generator_kwargs == FixedDeltaGeneratorKwargs(
        days=90
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad_kwargs",
    [
        [1, 2],
        {"days": 0},
        {"days": -3},
        {"unknown": 1},
    ],
)
def test_simulation_rejects_invalid_timestamp_generator_kwargs(
    french_simulation, bad_kwargs
):
    with pytest.raises(ValidationError):
        french_simulation.timestamp_generator_kwargs = bad_kwargs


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
