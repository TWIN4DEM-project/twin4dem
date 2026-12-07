import pytest

from common.models import Institution


@pytest.fixture
def government() -> Institution:
    return Institution.objects.get(pk=1)


@pytest.fixture
def parliament() -> Institution:
    return Institution.objects.get(pk=2)


@pytest.fixture
def court() -> Institution:
    return Institution.objects.get(pk=3)


@pytest.fixture
def user_cabinet(user_kind) -> Institution:
    return Institution.objects.create(kind=user_kind, label="Userland cabinet", size=10)
