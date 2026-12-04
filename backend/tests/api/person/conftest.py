import pytest

from common.models import Person


@pytest.fixture
def test_person_one(default_country) -> Person:
    return Person.objects.create(country=default_country, name="First Person")


@pytest.fixture
def test_person_two(default_country) -> Person:
    return Person.objects.create(country=default_country, name="Second Person")


@pytest.fixture
def user_person(test_user_country) -> Person:
    return Person.objects.create(country=test_user_country, name="User Country Person")
