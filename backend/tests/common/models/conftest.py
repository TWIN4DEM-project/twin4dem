from datetime import datetime, UTC

import pytest

from common.models import (
    Country,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    Simulation,
)


@pytest.fixture
def test_country(django_db_setup, django_db_blocker) -> Country:
    with django_db_blocker.unblock():
        return Country.objects.get(pk=1)


@pytest.fixture
def senat(france) -> Institution:
    taxonomy = InstitutionKind.objects.create(
        country=france,
        branch=InstitutionBranch.LEGISLATIVE,
        institution_name="senat",
        size=348,
    )
    return Institution.objects.create(
        kind=taxonomy,
        label="Senat2023",
        size=348,
    )


@pytest.fixture
def court(french_taxonomy) -> Institution:
    return Institution.objects.create(
        kind=french_taxonomy[InstitutionBranch.JUDICIARY],
        label="CC",
        size=9,
    )


@pytest.fixture
def french_simulation(test_settings, france, default_timeline) -> Simulation:
    return Simulation.objects.create(
        user_settings=test_settings,
        country=france,
        timeline=default_timeline,
        valid_at=datetime(2021, 1, 1, tzinfo=UTC),
    )
