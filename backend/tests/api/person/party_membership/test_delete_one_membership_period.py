from collections.abc import Callable

import pytest
from django.http import HttpResponse
from django.urls import reverse


pytestmark = pytest.mark.django_db


@pytest.fixture
def delete() -> Callable[..., HttpResponse]:
    def _(client, person_id, membership_period_id) -> HttpResponse:
        url = reverse(
            "party-membership-destroy-membership-period",
            args=[person_id, membership_period_id],
        )
        return client.delete(url)

    return _


def test_delete_membership_period_returns_204_without_body(
    admin_client, test_person_one, majority_party, make_party_member, delete
):
    membership_period = make_party_member(test_person_one, majority_party)

    response = delete(admin_client, test_person_one.id, membership_period.id)

    assert response.status_code == 204
    assert response.content == b""


def test_delete_membership_period_removes_it(
    admin_client, test_person_one, majority_party, make_party_member, delete
):
    membership_period = make_party_member(test_person_one, majority_party)

    delete(admin_client, test_person_one.id, membership_period.id)

    assert not test_person_one.membership_periods.exists()


def test_delete_membership_period_keeps_other_membership_periods_of_person(
    admin_client, test_person_one, majority_party, make_party_member, delete, dt
):
    first = make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    second = make_party_member(
        test_person_one, majority_party, valid_from=dt(2020), valid_to=dt(2030)
    )

    delete(admin_client, test_person_one.id, first.id)

    assert list(test_person_one.membership_periods) == [second]


def test_delete_membership_period_of_another_person_404(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_member,
    delete,
):
    other = make_party_member(test_person_two, majority_party)

    response = delete(admin_client, test_person_one.id, other.id)

    assert response.status_code == 404
    assert test_person_two.membership_periods.exists()


def test_delete_membership_period_unknown_person_404(admin_client, delete):
    response = delete(admin_client, 0, 1)

    assert response.status_code == 404
    assert response.json() == {
        "personId": 0,
        "membershipPeriodId": 1,
        "message": "No Person matches the given query.",
    }


def test_delete_membership_period_unknown_membership_period_404(
    admin_client, test_person_one, delete
):
    response = delete(admin_client, test_person_one.id, 0)

    assert response.status_code == 404
    assert response.json() == {
        "personId": test_person_one.id,
        "membershipPeriodId": 0,
        "message": "No PartyMembershipPeriod matches the given query.",
    }


def test_delete_membership_period_non_numeric_membership_period_400(
    admin_client, test_person_one, delete
):
    response = delete(admin_client, test_person_one.id, "first")

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "membershipPeriodId": "first",
        "message": "A valid integer is required.",
    }


def test_delete_membership_period_anonymous_401(client, test_person_one, delete):
    response = delete(client, test_person_one.id, 1)

    assert response.status_code == 401
    assert response.json() == {
        "personId": test_person_one.id,
        "membershipPeriodId": 1,
        "message": "Authentication credentials were not provided.",
    }


def test_delete_membership_period_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, make_party_member, delete
):
    membership_period = make_party_member(test_person_one, majority_party)

    response = delete(user_client, test_person_one.id, membership_period.id)

    assert response.status_code == 403
    assert response.json() == {
        "personId": test_person_one.id,
        "membershipPeriodId": membership_period.id,
        "message": "You do not have permission to perform this action.",
    }
    assert test_person_one.membership_periods.exists()


def test_delete_membership_period_regular_user_own_person_204(
    user_client, user_person, user_party, make_party_member, delete
):
    membership_period = make_party_member(user_person, user_party)

    response = delete(user_client, user_person.id, membership_period.id)

    assert response.status_code == 204
