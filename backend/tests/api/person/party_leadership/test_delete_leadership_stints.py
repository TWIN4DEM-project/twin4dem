from collections.abc import Callable

import pytest
from django.http import HttpResponse
from django.urls import reverse


pytestmark = pytest.mark.django_db


@pytest.fixture
def delete() -> Callable[..., HttpResponse]:
    def _(client, person_id) -> HttpResponse:
        return client.delete(reverse("party-leadership-detail", args=[person_id]))

    return _


def test_delete_returns_204_without_body(
    admin_client, test_person_one, majority_party, make_party_leader, delete
):
    make_party_leader(test_person_one, majority_party)

    response = delete(admin_client, test_person_one.id)

    assert response.status_code == 204
    assert response.content == b""


def test_delete_removes_stints_of_person(
    admin_client, test_person_one, majority_party, make_party_leader, delete
):
    make_party_leader(test_person_one, majority_party)

    delete(admin_client, test_person_one.id)

    assert not test_person_one.leadership_stints.exists()


def test_delete_keeps_stints_of_other_people(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_leader,
    delete,
):
    make_party_leader(test_person_one, majority_party)
    make_party_leader(test_person_two, majority_party)

    delete(admin_client, test_person_one.id)

    assert test_person_two.leadership_stints.exists()


def test_delete_keeps_person(
    admin_client, test_person_one, majority_party, make_party_leader, delete
):
    make_party_leader(test_person_one, majority_party)

    delete(admin_client, test_person_one.id)

    test_person_one.refresh_from_db()


def test_delete_unknown_person_404(admin_client, delete):
    response = delete(admin_client, 0)

    assert response.status_code == 404
    assert response.json() == {
        "personId": 0,
        "message": "No Person matches the given query.",
    }


def test_delete_anonymous_401(client, test_person_one, delete):
    response = delete(client, test_person_one.id)

    assert response.status_code == 401
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "Authentication credentials were not provided.",
    }


def test_delete_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, make_party_leader, delete
):
    make_party_leader(test_person_one, majority_party)

    response = delete(user_client, test_person_one.id)

    assert response.status_code == 403
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "You do not have permission to perform this action.",
    }
    assert test_person_one.leadership_stints.exists()


def test_delete_regular_user_own_person_204(
    user_client, user_person, user_party, make_party_leader, delete
):
    make_party_leader(user_person, user_party)

    response = delete(user_client, user_person.id)

    assert response.status_code == 204
