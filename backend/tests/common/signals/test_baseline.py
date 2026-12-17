from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings as dj_settings
from django.core.management import call_command
from django.db.models.signals import post_save

from common.models import (
    Country,
    OfficeSpan,
    Person,
    UserSettings,
    VirtualTimeline,
)
from common.signals import create_default_settings, seed_baseline_for_new_user

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def baseline_fixture(data_dir, tmp_path) -> Path:
    output = tmp_path / "baseline.json.gz"
    call_command(
        "build_baseline",
        f"--source={data_dir / 'baseline'}",
        f"--output={output}",
        f"--conflicts-dir={tmp_path / 'conflicts'}",
    )
    return output


@pytest.fixture
def auto_seed_enabled(settings, baseline_fixture) -> Path:
    settings.AUTO_SEED = True
    settings.AUTO_SEED_FIXTURE_PATH = baseline_fixture
    return baseline_fixture


def test_auto_seed_disabled_by_default_skips_seeding(
    django_user_model, settings, baseline_fixture
):
    settings.AUTO_SEED = False
    settings.AUTO_SEED_FIXTURE_PATH = baseline_fixture
    before = Country.objects.count()

    django_user_model.objects.create_user("alice", password="pw")

    assert Country.objects.count() == before


def test_auto_seed_populates_new_user_default_settings(
    django_user_model, auto_seed_enabled
):
    user = django_user_model.objects.create_user("alice", password="pw")
    user_settings = UserSettings.objects.get(
        user=user, label=UserSettings.DEFAULT_LABEL
    )
    timeline = user_settings.timelines.get(label=VirtualTimeline.DEFAULT_LABEL)

    france = Country.objects.get(user_settings=user_settings, name="France")
    assert Person.objects.filter(country=france).count() == 4
    assert (
        OfficeSpan.objects.filter(
            institution__kind__country=france, timelines=timeline
        ).count()
        == 6
    )


def test_auto_seed_isolates_baseline_data_across_multiple_users(
    django_user_model, auto_seed_enabled
):
    alice = django_user_model.objects.create_user("alice", password="pw")
    bob = django_user_model.objects.create_user("bob", password="pw")

    alice_country = Country.objects.get(user_settings__user=alice, name="France")
    bob_country = Country.objects.get(user_settings__user=bob, name="France")
    assert alice_country.pk != bob_country.pk
    assert Person.objects.filter(country=alice_country).count() == 4
    assert Person.objects.filter(country=bob_country).count() == 4


def test_auto_seed_ignores_existing_user_updates(django_user_model, auto_seed_enabled):
    with patch("common.signals._baseline.load_baseline_data") as mock_load:
        user = django_user_model.objects.create_user("alice", password="pw")
        mock_load.reset_mock()

        user.email = "alice@example.org"
        user.save()

    mock_load.assert_not_called()


def test_auto_seed_ignores_raw_saves(django_user_model, auto_seed_enabled):
    user = django_user_model(username="raw-user")
    user.save_base(raw=True)

    assert not Country.objects.filter(user_settings__user=user).exists()


def test_auto_seed_skips_gracefully_when_fixture_missing(
    django_user_model, settings, tmp_path, caplog
):
    settings.AUTO_SEED = True
    settings.AUTO_SEED_FIXTURE_PATH = tmp_path / "missing.json.gz"
    before = Country.objects.count()

    user = django_user_model.objects.create_user("alice", password="pw")

    assert user.pk is not None
    assert Country.objects.count() == before
    assert "missing.json.gz" in caplog.text


def test_auto_seed_skips_gracefully_when_default_settings_missing(
    django_user_model, settings, baseline_fixture, caplog
):
    settings.AUTO_SEED = False
    user = django_user_model.objects.create_user("alice", password="pw")
    UserSettings.objects.filter(user=user).delete()
    settings.AUTO_SEED = True
    settings.AUTO_SEED_FIXTURE_PATH = baseline_fixture

    seed_baseline_for_new_user(django_user_model, user, created=True)

    assert not Country.objects.filter(name="France").exists()
    assert "Default UserSettings not found" in caplog.text


def test_seed_signal_is_registered_after_create_default_settings(django_user_model):
    receivers = list(post_save._live_receivers(django_user_model)[0])

    assert receivers.index(create_default_settings) < receivers.index(
        seed_baseline_for_new_user
    )


def test_seed_signal_runs_independently_of_create_default_settings(
    django_user_model, auto_seed_enabled
):
    with patch("common.signals._baseline.load_baseline_data") as mock_load:
        user = django_user_model.objects.create_user("alice", password="pw")

    expected_settings = UserSettings.objects.get(
        user=user, label=UserSettings.DEFAULT_LABEL
    )
    mock_load.assert_called_once_with(
        Path(dj_settings.AUTO_SEED_FIXTURE_PATH),
        user_settings=expected_settings,
    )
