import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from common.models.person import Person


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(name="Joey Diaz", dob="1963-02-19"),
        dict(name="Jean Vicompte", dod="2023-11-20"),
        dict(name="Karl Dorf"),
    ],
    ids=["name-dob", "name-dod", "just-name"],
)
def test_ok_person(france, kwargs):
    p = Person.objects.create(country=france, **kwargs)

    assert p is not None
    assert isinstance(p.id, int)


def test_person_without_name_raises_integrity_error(france):
    with pytest.raises(IntegrityError) as err_proxy:
        Person.objects.create(
            name=None, dob="1990-01-01", dod="1994-12-31", country=france
        )

    assert err_proxy.value is not None
    assert str(err_proxy.value) == "NOT NULL constraint failed: people.name"


def test_person_without_country_raises_integrity_error(france):
    with pytest.raises(IntegrityError) as err_proxy:
        Person.objects.create(
            name="Lulu Lemon", dob="1990-01-01", dod="1994-12-31", country=None
        )

    assert err_proxy.value is not None
    assert str(err_proxy.value) == "NOT NULL constraint failed: people.country_id"


@pytest.mark.django_db(transaction=True)
def test_person_with_wrong_country_raises_integrity_error():
    with pytest.raises(IntegrityError) as err_proxy:
        Person.objects.create(
            name="Lulu Lemon", dob="1990-01-01", dod="1994-12-31", country_id=-2
        )

    assert err_proxy.value is not None
    assert str(err_proxy.value) == "FOREIGN KEY constraint failed"


def test_person_with_dod_before_dob_raises_integrity_error(france):
    with pytest.raises(IntegrityError) as err_proxy:
        Person.objects.create(
            name="Alphonse Godot", dob="1995-01-01", dod="1994-12-31", country=france
        )

    assert err_proxy.value is not None
    assert str(err_proxy.value) == "CHECK constraint failed: people_dod_after_dob"


def test_clean_person_with_dod_after_dob_raises_validation_error(france):
    with pytest.raises(ValidationError) as err_proxy:
        p = Person(
            name="Alphonse Godot", dob="1995-01-01", dod="1994-12-31", country=france
        )
        p.clean()

    assert err_proxy.value is not None
    assert err_proxy.value.messages == ["Date of death must follow date of birth"]


def test_people_without_source_id_are_saved(france):
    Person.objects.create(name="Karl Dorf", country=france)
    Person.objects.create(name="Lulu Lemon", country=france)

    source_ids = Person.objects.filter(country=france).values_list(
        "source_id", flat=True
    )
    assert list(source_ids) == [None, None]


def test_person_with_duplicate_source_id_raises_integrity_error(france):
    Person.objects.create(name="Karl Dorf", source_id="wp4-person-001", country=france)

    with pytest.raises(IntegrityError) as err_proxy:
        Person.objects.create(
            name="Lulu Lemon", source_id="wp4-person-001", country=france
        )

    assert (
        str(err_proxy.value)
        == "UNIQUE constraint failed: people.country_id, people.source_id"
    )


def test_two_countries_can_share_same_source_id(france, test_country):
    first = Person.objects.create(
        name="Karl Dorf", source_id="wp4-person-001", country=france
    )
    second = Person.objects.create(
        name="Karl Dorf", source_id="wp4-person-001", country=test_country
    )

    assert first.source_id == second.source_id == "wp4-person-001"


def test_clean_person_without_source_id_is_valid(france):
    person = Person(name="Karl Dorf", country=france)

    person.full_clean()

    assert person.source_id is None


def test_clean_person_with_too_long_source_id_raises_validation_error(france):
    person = Person(name="Karl Dorf", source_id="x" * 256, country=france)

    with pytest.raises(ValidationError) as err_proxy:
        person.full_clean()

    assert err_proxy.value.message_dict == {
        "source_id": ["Ensure this value has at most 255 characters (it has 256)."]
    }
