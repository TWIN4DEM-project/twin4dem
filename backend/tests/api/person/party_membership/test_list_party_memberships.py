from datetime import datetime, UTC, timedelta
from operator import itemgetter

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _list_url() -> str:
    return reverse("party-membership-list")


def test_list_active_membership_without_timeline(
    admin_client, test_person_one, majority_party, make_party_member
):
    membership_period = make_party_member(test_person_one, majority_party)

    response = admin_client.get(_list_url())

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": test_person_one.id,
            "name": "First Person",
            "activeMemberships": [
                {
                    "id": membership_period.id,
                    "partyId": majority_party.id,
                    "party": majority_party.label,
                    "timelineId": None,
                    "timeline": "*",
                    "validFrom": None,
                    "validTo": None,
                }
            ],
        }
    ]


def test_list_active_membership_once_per_timeline(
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

    response = admin_client.get(_list_url())

    [person] = response.json()
    start, end = "2010-01-01T00:00:00Z", "2030-01-01T00:00:00Z"
    fields = itemgetter("id", "timelineId", "timeline", "validFrom", "validTo")
    assert [fields(entry) for entry in person["activeMemberships"]] == [
        (membership_period.id, default_timeline.id, "default", start, end),
        (membership_period.id, alternate_timeline.id, "alternate", start, end),
    ]


def test_list_different_parties_on_different_timelines(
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

    response = admin_client.get(_list_url())

    [person] = response.json()
    fields = itemgetter("partyId", "timeline")
    assert [fields(entry) for entry in person["activeMemberships"]] == [
        (majority_party.id, "default"),
        (opposition_party.id, "alternate"),
    ]


def test_list_excludes_past_and_future_memberships(
    admin_client, test_person_one, majority_party, make_party_member, dt
):
    # why minutes? it's a safe assumption that these statements execute in 1 minute
    past_date = datetime.now(UTC) - timedelta(minutes=1)
    future_date = datetime.now(UTC) + timedelta(minutes=1)
    make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=past_date
    )
    make_party_member(test_person_one, majority_party, valid_from=future_date)

    response = admin_client.get(_list_url())

    assert response.json() == []


def test_list_only_the_current_membership_after_rejoining(
    admin_client, test_person_one, majority_party, make_party_member, dt
):
    make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    rejoined = make_party_member(test_person_one, majority_party, valid_from=dt(2015))

    response = admin_client.get(_list_url())

    [person] = response.json()
    assert [entry["id"] for entry in person["activeMemberships"]] == [rejoined.id]


def test_list_filtered_by_person(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_member,
):
    make_party_member(test_person_one, majority_party)
    make_party_member(test_person_two, majority_party)

    response = admin_client.get(_list_url(), {"person": test_person_two.id})

    assert [person["id"] for person in response.json()] == [test_person_two.id]


def test_list_filtered_by_party(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    opposition_party,
    make_party_member,
):
    make_party_member(test_person_one, majority_party)
    make_party_member(test_person_two, opposition_party)

    response = admin_client.get(_list_url(), {"party": opposition_party.id})

    assert [person["id"] for person in response.json()] == [test_person_two.id]


@pytest.mark.parametrize(
    "query, errors",
    [
        ({"person": "John"}, {"person": ["A valid integer is required."]}),
        ({"party": "Tories"}, {"party": ["A valid integer is required."]}),
    ],
)
def test_list_invalid_filter_400(admin_client, query, errors):
    response = admin_client.get(_list_url(), query)

    assert response.status_code == 400
    assert response.json() == errors


def test_list_anonymous_unauthorized(client):
    response = client.get(_list_url())

    assert response.status_code == 401


def test_regular_user_lists_only_own_data(
    user_client,
    test_person_one,
    majority_party,
    user_person,
    user_party,
    make_party_member,
):
    make_party_member(test_person_one, majority_party)
    make_party_member(user_person, user_party)

    response = user_client.get(_list_url())

    assert [person["id"] for person in response.json()] == [user_person.id]


def test_regular_user_lists_membership_of_a_party_from_another_country(
    user_client, user_person, majority_party, make_party_member
):
    # the majority party is registered in the default country, not in the user's
    make_party_member(user_person, majority_party)

    response = user_client.get(_list_url())

    [person] = response.json()
    assert [entry["partyId"] for entry in person["activeMemberships"]] == [
        majority_party.id
    ]


def test_superuser_lists_all_data(
    admin_client,
    test_person_one,
    majority_party,
    user_person,
    user_party,
    make_party_member,
):
    make_party_member(test_person_one, majority_party)
    make_party_member(user_person, user_party)

    response = admin_client.get(_list_url())

    assert [person["id"] for person in response.json()] == [
        test_person_one.id,
        user_person.id,
    ]
