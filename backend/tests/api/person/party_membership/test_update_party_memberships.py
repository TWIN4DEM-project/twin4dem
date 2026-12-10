from django.http import HttpResponse
from django.urls import reverse

import pytest

pytestmark = pytest.mark.django_db


def _update(client, person_id, body: dict) -> HttpResponse:
    url = reverse("party-membership-detail", args=[person_id])
    return client.put(url, body, content_type="application/json")


def _membership_period_ids(person) -> list[int]:
    return list(person.membership_periods.values_list("id", flat=True))


def test_update_replaces_membership_periods_with_202(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    dt,
    make_membership_period_body,
):
    old = make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    membership_period = make_membership_period_body(
        majority_party, validFrom=dt(2000).isoformat(), validTo=dt(2010).isoformat()
    )

    response = _update(
        admin_client, test_person_one.id, {"memberOf": [membership_period]}
    )

    assert response.status_code == 202
    [row] = response.json()["memberOf"]
    assert row["id"] != old.id
    assert _membership_period_ids(test_person_one) == [row["id"]]


def test_update_keeps_membership_periods_of_other_people(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_member,
    make_membership_period_body,
):
    make_party_member(test_person_one, majority_party)
    other = make_party_member(test_person_two, majority_party)
    membership_period = make_membership_period_body(majority_party)

    _update(admin_client, test_person_one.id, {"memberOf": [membership_period]})

    assert _membership_period_ids(test_person_two) == [other.id]


@pytest.mark.parametrize(
    "body",
    [{"memberOf": [{"partyId": 0}]}, {"memberOf": []}, {}],
    ids=["invalid", "empty", "missing"],
)
def test_update_rejected_request_keeps_previous_membership_periods_400(
    admin_client, test_person_one, majority_party, make_party_member, body
):
    old = make_party_member(test_person_one, majority_party)

    response = _update(admin_client, test_person_one.id, body)

    assert response.status_code == 400
    assert _membership_period_ids(test_person_one) == [old.id]


def test_update_conflicting_membership_periods_keep_previous_ones_409(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    make_membership_period_body,
):
    old = make_party_member(test_person_one, majority_party)
    membership_period = make_membership_period_body(majority_party)

    response = _update(
        admin_client,
        test_person_one.id,
        {"memberOf": [membership_period, membership_period]},
    )

    assert response.status_code == 409
    assert _membership_period_ids(test_person_one) == [old.id]


def test_update_unknown_person_404(
    admin_client, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _update(admin_client, 0, {"memberOf": [membership_period]})

    assert response.status_code == 404


def test_update_anonymous_401(
    client, test_person_one, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _update(client, test_person_one.id, {"memberOf": [membership_period]})

    assert response.status_code == 401


def test_update_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _update(
        user_client, test_person_one.id, {"memberOf": [membership_period]}
    )

    assert response.status_code == 403


def test_update_regular_user_own_person_202(
    user_client, user_person, user_party, make_membership_period_body
):
    membership_period = make_membership_period_body(user_party)

    response = _update(user_client, user_person.id, {"memberOf": [membership_period]})

    assert response.status_code == 202
