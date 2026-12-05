from collections.abc import Callable

import pytest
from django.http import HttpResponse
from django.urls import reverse


pytestmark = pytest.mark.django_db


@pytest.fixture
def put() -> Callable[..., HttpResponse]:
    def _(client, person_id, *stints) -> HttpResponse:
        url = reverse("party-leadership-detail", args=[person_id])
        return client.put(
            url, {"stints": list(stints)}, content_type="application/json"
        )

    return _


def _stint_ids(person) -> list[int]:
    return list(person.leadership_stints.values_list("id", flat=True))


def test_update_replaces_stints_with_202(
    admin_client,
    test_person_one,
    majority_party,
    make_party_leader,
    put,
    dt,
    make_stint_body,
):
    old = make_party_leader(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )

    response = put(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party, validFrom=dt(2000).isoformat(), validTo=dt(2010).isoformat()
        ),
    )

    assert response.status_code == 202
    [row] = response.json()["leaderOf"]
    assert row["id"] != old.id
    assert _stint_ids(test_person_one) == [row["id"]]


def test_update_keeps_stints_of_other_people(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_leader,
    put,
    make_stint_body,
):
    make_party_leader(test_person_one, majority_party)
    other = make_party_leader(test_person_two, majority_party)

    put(admin_client, test_person_one.id, make_stint_body(majority_party))

    assert _stint_ids(test_person_two) == [other.id]


@pytest.mark.parametrize("stints", [[{"partyId": 0}], []], ids=["invalid", "empty"])
def test_update_rejected_request_keeps_previous_stints_400(
    admin_client, test_person_one, majority_party, make_party_leader, put, stints
):
    old = make_party_leader(test_person_one, majority_party)

    response = put(admin_client, test_person_one.id, *stints)

    assert response.status_code == 400
    assert _stint_ids(test_person_one) == [old.id]


def test_update_conflicting_stints_keep_previous_stints_409(
    admin_client,
    test_person_one,
    majority_party,
    make_party_leader,
    put,
    make_stint_body,
):
    old = make_party_leader(test_person_one, majority_party)

    response = put(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
        make_stint_body(majority_party),
    )

    assert response.status_code == 409
    assert _stint_ids(test_person_one) == [old.id]


def test_update_unknown_person_404(admin_client, majority_party, put, make_stint_body):
    response = put(admin_client, 0, make_stint_body(majority_party))

    assert response.status_code == 404


def test_update_anonymous_401(
    client, test_person_one, majority_party, put, make_stint_body
):
    response = put(client, test_person_one.id, make_stint_body(majority_party))

    assert response.status_code == 401


def test_update_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, put, make_stint_body
):
    response = put(user_client, test_person_one.id, make_stint_body(majority_party))

    assert response.status_code == 403


def test_update_regular_user_own_person_202(
    user_client, user_person, user_party, put, make_stint_body
):
    response = put(user_client, user_person.id, make_stint_body(user_party))

    assert response.status_code == 202
