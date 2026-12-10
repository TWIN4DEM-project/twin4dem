import pytest

from common.models import (
    Country,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    Party,
    UserSettings,
)


@pytest.fixture
def staff_user(django_user_model):
    return django_user_model.objects.create_user(
        username="clerk", password="clerk-pass", is_staff=True
    )


@pytest.fixture
def staff_settings(staff_user) -> UserSettings:
    return staff_user.user_settings.get(label=UserSettings.DEFAULT_LABEL)


@pytest.fixture
def france(test_settings) -> Country:
    return Country.objects.create(user_settings=test_settings, name="France")


@pytest.fixture
def french_taxonomy(france) -> dict[str, InstitutionKind]:
    """The taxonomy from the 'User Settings — Next' example in the docs."""
    return {
        branch: InstitutionKind.objects.create(
            country=france, branch=branch, institution_name=type_, size=size
        )
        for branch, type_, size in (
            (InstitutionBranch.EXECUTIVE, "cabinet", 15),
            (InstitutionBranch.LEGISLATIVE, "assemblee nationale", 100),
            (InstitutionBranch.JUDICIARY, "conseil constitutionnel", 9),
        )
    }


@pytest.fixture
def cabinet(french_taxonomy) -> Institution:
    return Institution.objects.create(
        kind=french_taxonomy[InstitutionBranch.EXECUTIVE],
        label="Castex",
        size=15,
    )


@pytest.fixture
def assemblee(french_taxonomy) -> Institution:
    return Institution.objects.create(
        kind=french_taxonomy[InstitutionBranch.LEGISLATIVE],
        label="RN2022",
        size=100,
    )


@pytest.fixture
def renaissance(france) -> Party:
    return Party.objects.create(country=france, label="Renaissance")
