
from collections.abc import Callable

import pytest
from django.http import HttpResponse
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.fixture
def delete() -> Callable[..., HttpResponse]:
    def _(client, person_id, stint_id) -> HttpResponse:
        url = reverse("party-leadership-destroy-stint", args=[person_id, stint_id])
        return client.delete(url)

    return _


def test_delete_stint_returns_204_without_body(
    admin_client, test_person_one, majority_party, make_party_leader, delete
):
    stint = make_party_leader(test_person_one, majority_party)

    response = delete(admin_client, test_person_one.id, stint.id)

    assert response.status_code == 204
    assert response.content == b""


def test_delete_stint_removes_stint(
    admin_client, test_person_one, majority_party, make_party_leader, delete
):
    stint = make_party_leader(test_person_one, majority_party)

    delete(admin_client, test_person_one.id, stint.id)

    assert not test_person_one.leadership_stints.exists()


def test_delete_stint_keeps_other_stints_of_person(
    admin_client, test_person_one, majority_party, make_party_leader, delete, dt
):
    first = make_party_leader(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )

    second = make_party_leader(
        test_person_one, majority_party, valid_from=dt(2020), valid_to=dt(2030)
    )

    delete(admin_client, test_person_one.id, first.id)

    assert list(test_person_one.leadership_stints) == [second]


def test_delete_stint_of_another_person_404(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_leader,
    delete,
):
    other = make_party_leader(test_person_two, majority_party)

    response = delete(admin_client, test_person_one.id, other.id)

    assert response.status_code == 404
    assert test_person_two.leadership_stints.exists()


def test_delete_stint_unknown_person_404(admin_client, delete):
    response = delete(admin_client, 0, 1)

    assert response.status_code == 404
    assert response.json() == {
        "personId": 0,
        "leadershipStintId": 1,
        "message": "No Person matches the given query.",
    }


def test_delete_stint_unknown_stint_404(admin_client, test_person_one, delete):
    response = delete(admin_client, test_person_one.id, 0)

    assert response.status_code == 404
    assert response.json() == {
        "personId": test_person_one.id,
        "leadershipStintId": 0,
        "message": "No PartyLeadershipStint matches the given query.",
    }


def test_delete_stint_non_numeric_stint_400(admin_client, test_person_one, delete):
    response = delete(admin_client, test_person_one.id, "first")

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "leadershipStintId": "first",
        "message": "A valid integer is required.",
    }


def test_delete_stint_anonymous_401(client, test_person_one, delete):
    response = delete(client, test_person_one.id, 1)

    assert response.status_code == 401
    assert response.json() == {
        "personId": test_person_one.id,
        "leadershipStintId": 1,
        "message": "Authentication credentials were not provided.",
    }


def test_delete_stint_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, make_party_leader, delete
):
    stint = make_party_leader(test_person_one, majority_party)

    response = delete(user_client, test_person_one.id, stint.id)

    assert response.status_code == 403
    assert response.json() == {
        "personId": test_person_one.id,
        "leadershipStintId": stint.id,
        "message": "You do not have permission to perform this action.",
    }
    assert test_person_one.leadership_stints.exists()


def test_delete_stint_regular_user_own_person_204(
    user_client, user_person, user_party, make_party_leader, delete
):
    stint = make_party_leader(user_person, user_party)

    response = delete(user_client, user_person.id, stint.id)

    assert response.status_code == 204
