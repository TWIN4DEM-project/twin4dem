import importlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

import pytest
from django.core.management import call_command
from common.models import (
    Simulation,
    SimulationInstitution,
    InstitutionBranch,
    Country,
    Party,
)
from common.models import (
    SubmodelType,
    UserSettings,
    VirtualTimeline,
)


@pytest.fixture(autouse=True)
def celery_eager(settings):
    """
    Make Celery tasks execute synchronously in tests.
    That way .delay().get() just runs the function directly.
    """
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_TASK_EAGER_PROPAGATES = True


@pytest.fixture(scope="session", autouse=True)
def load_celery():
    importlib.import_module("twin4dem.celery")


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return Path(__file__).resolve().parent / "data"


@pytest.fixture(scope="session")
def load_json(data_dir) -> Callable[[str], dict]:
    def _(filename: str) -> dict:
        with open(data_dir / filename, "r") as fp:
            return json.load(fp)

    return _


@pytest.fixture
def dt() -> Callable[..., datetime]:
    """Build a UTC datetime, defaulting to January 1st."""

    def make(year: int, month: int = 1, day: int = 1) -> datetime:
        return datetime(year, month, day, tzinfo=UTC)

    return make


@pytest.fixture
def load_pydantic(load_json) -> Callable[[str], dict]:
    def _(filename: str) -> dict:
        return {
            "__pydantic_model__": "GovernmentConfig",
            "data": load_json(filename),
        }

    return _


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker, data_dir):
    with django_db_blocker.unblock():
        call_command("loaddata", "user_data.json")
        call_command("loaddata", "user_settings.json")
        call_command("loaddata", "world.json")
        assert VirtualTimeline.objects.get(pk=1).user_settings_id == 1


@pytest.fixture
def admin_user(django_db_setup, django_user_model):
    return django_user_model.objects.get(username="test_admin")


@pytest.fixture
def test_settings(admin_user):
    return UserSettings.objects.get(user=admin_user)


@pytest.fixture
def test_user(django_user_model):
    return django_user_model.objects.get(username="test_user")


@pytest.fixture
def test_user_settings(test_user):
    return UserSettings.objects.get(user=test_user)


@pytest.fixture
def default_country(django_db_setup):
    return Country.objects.get(pk=1)


@pytest.fixture
def majority_party(django_db_setup, django_db_blocker) -> Party:
    with django_db_blocker.unblock():
        return Party.objects.get(pk=1)


@pytest.fixture
def opposition_party(django_db_setup, django_db_blocker) -> Party:
    with django_db_blocker.unblock():
        return Party.objects.get(pk=2)


@pytest.fixture
def default_timeline(test_settings) -> VirtualTimeline:
    return test_settings.timelines.get(label=VirtualTimeline.DEFAULT_LABEL)


@pytest.fixture
def alternate_timeline(test_settings) -> VirtualTimeline:
    return VirtualTimeline.objects.create(
        user_settings=test_settings, label="alternate"
    )


@pytest.fixture
def simulation_id(request) -> int:
    return getattr(request, "param", 1)


@pytest.fixture
def load_simulation(db, django_db_blocker):
    """
    Load a fixture file and return Simulation(pk=simulation_id).
    Keeps the DB-first approach consistent across branches.
    """

    def _load(fixture_file: str, simulation_id: int = 1) -> Simulation:
        with django_db_blocker.unblock():
            call_command("loaddata", fixture_file)
            return Simulation.objects.get(pk=simulation_id)

    return _load


@pytest.fixture
def judiciary_log_simulation(load_simulation):
    return load_simulation("complete/judiciary_simulation.json", 3)


@pytest.fixture
def legislative_log_simulation(load_simulation):
    return load_simulation("complete/legislative_simulation.json", 1)


@pytest.fixture
def log_simulation_type(request):
    return getattr(request, "param", SubmodelType.LEGISLATIVE)


@pytest.fixture
def log_simulation(
    request, legislative_log_simulation, judiciary_log_simulation, log_simulation_type
):
    match log_simulation_type:
        case (SubmodelType.EXECUTIVE, SubmodelType.LEGISLATIVE):
            return legislative_log_simulation
        case _:
            return judiciary_log_simulation


@pytest.fixture
def executive_simulation(load_simulation, simulation_id):
    return load_simulation(
        f"executive/scenario{simulation_id}.json", simulation_id=simulation_id
    )


@pytest.fixture
def simulation_institution():
    """
    Generic helper to fetch the institution of a kind taking part in a simulation.
    Usage: simulation_institution(simulation, "cabinet") -> SimulationInstitution
    """

    def _get(simulation, branch: InstitutionBranch) -> SimulationInstitution:
        obj = simulation.institutions.filter(institution__kind__branch=branch).first()
        assert obj is not None, (
            f"No {branch} institutions found in Simulation(id={simulation.id})."
            f"Did you load the right fixture?"
        )
        return obj

    return _get
