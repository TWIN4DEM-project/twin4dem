from operator import itemgetter

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _detail_url(person_id) -> str:
    return reverse("party-membership-detail", args=[person_id])


def test_get_person_without_memberships(admin_client, test_person_one):
    response = admin_client.get(_detail_url(test_person_one.id))

    assert response.json() == {
        "id": test_person_one.id,
        "name": "First Person",
        "memberOf": [],
    }


def test_get_membership_without_timeline(
    admin_client, test_person_one, majority_party, make_party_member
):
    membership_period = make_party_member(test_person_one, majority_party)

    response = admin_client.get(_detail_url(test_person_one.id))

    assert response.json()["memberOf"] == [
        {
            "id": membership_period.id,
            "partyId": majority_party.id,
            "party": majority_party.label,
            "timelineId": None,
            "timeline": "*",
            "validFrom": None,
            "validTo": None,
        }
    ]


def test_get_membership_once_per_timeline(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    make_party_member,
    dt,
):
    membership_period = make_party_member(
        test_person_one,
        majority_party,
        [default_timeline, alternate_timeline],
        dt(2010),
        dt(2030),
    )

    response = admin_client.get(_detail_url(test_person_one.id))

    start, end = "2010-01-01T00:00:00Z", "2030-01-01T00:00:00Z"
    fields = itemgetter("id", "timelineId", "timeline", "validFrom", "validTo")
    assert [fields(entry) for entry in response.json()["memberOf"]] == [
        (membership_period.id, default_timeline.id, "default", start, end),
        (membership_period.id, alternate_timeline.id, "alternate", start, end),
    ]


def test_get_different_parties_on_different_timelines(
    admin_client,
    test_person_one,
    majority_party,
    opposition_party,
    default_timeline,
    alternate_timeline,
    make_party_member,
):
    make_party_member(test_person_one, majority_party, [default_timeline])
    make_party_member(test_person_one, opposition_party, [alternate_timeline])

    response = admin_client.get(_detail_url(test_person_one.id))

    fields = itemgetter("partyId", "timeline")
    assert [fields(entry) for entry in response.json()["memberOf"]] == [
        (majority_party.id, "default"),
        (opposition_party.id, "alternate"),
    ]


def test_get_includes_past_and_future_memberships(
    admin_client,
    test_person_one,
    majority_party,
    opposition_party,
    make_party_member,
    dt,
):
    past = make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    future = make_party_member(test_person_one, opposition_party, valid_from=dt(2100))

    response = admin_client.get(_detail_url(test_person_one.id))

    assert [entry["id"] for entry in response.json()["memberOf"]] == [
        past.id,
        future.id,
    ]


def test_get_both_memberships_after_rejoining(
    admin_client, test_person_one, majority_party, make_party_member, dt
):
    first = make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    rejoined = make_party_member(test_person_one, majority_party, valid_from=dt(2015))

    response = admin_client.get(_detail_url(test_person_one.id))

    fields = itemgetter("id", "partyId", "timeline")
    assert [fields(entry) for entry in response.json()["memberOf"]] == [
        (first.id, majority_party.id, "*"),
        (rejoined.id, majority_party.id, "*"),
    ]


def test_get_shows_only_the_requested_person(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_member,
):
    own = make_party_member(test_person_one, majority_party)
    make_party_member(test_person_two, majority_party)

    response = admin_client.get(_detail_url(test_person_one.id))

    assert [entry["id"] for entry in response.json()["memberOf"]] == [own.id]


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_unknown_person_404(admin_client, method):
    make_request = getattr(admin_client, method)

    response = make_request(_detail_url(0))

    assert response.status_code == 404


def test_get_non_numeric_person_id_400(admin_client):
    response = admin_client.get(_detail_url("John"))

    assert response.status_code == 400
    assert response.json() == {"person": ["A valid integer is required."]}


def test_head_success_without_body(admin_client, test_person_one):
    response = admin_client.head(_detail_url(test_person_one.id))

    assert response.status_code == 200
    assert response.content == b""


def test_get_anonymous_unauthorized(client):
    response = client.get(_detail_url(1))

    assert response.status_code == 401


def test_regular_user_gets_own_person(
    user_client, user_person, user_party, make_party_member
):
    make_party_member(user_person, user_party)

    response = user_client.get(_detail_url(user_person.id))

    assert response.status_code == 200


def test_regular_user_gets_membership_of_a_party_from_another_country(
    user_client, user_person, majority_party, make_party_member
):
    # the majority party is registered in the default country, not in the user's
    make_party_member(user_person, majority_party)

    response = user_client.get(_detail_url(user_person.id))

    assert [entry["partyId"] for entry in response.json()["memberOf"]] == [
        majority_party.id
    ]


def test_regular_user_gets_another_users_person_403(
    user_client, test_person_one, majority_party, make_party_member
):
    make_party_member(test_person_one, majority_party)

    response = user_client.get(_detail_url(test_person_one.id))

    assert response.status_code == 403


def test_superuser_gets_another_users_person(
    admin_client, user_person, user_party, make_party_member
):
    make_party_member(user_person, user_party)

    response = admin_client.get(_detail_url(user_person.id))

    assert response.status_code == 200
