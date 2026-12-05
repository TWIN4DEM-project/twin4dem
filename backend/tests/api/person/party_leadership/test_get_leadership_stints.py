from operator import itemgetter

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _detail_url(person_id) -> str:
    return reverse("party-leadership-detail", args=[person_id])


def test_get_person_without_leadership(admin_client, test_person_one):
    response = admin_client.get(_detail_url(test_person_one.id))

    assert response.json() == {
        "id": test_person_one.id,
        "name": "First Person",
        "leaderOf": [],
    }


def test_get_leadership_without_timeline(
    admin_client, test_person_one, majority_party, make_party_leader
):
    stint = make_party_leader(test_person_one, majority_party)

    response = admin_client.get(_detail_url(test_person_one.id))

    assert response.json()["leaderOf"] == [
        {
            "id": stint.id,
            "partyId": majority_party.id,
            "party": majority_party.label,
            "timelineId": None,
            "timeline": "*",
            "validFrom": None,
            "validTo": None,
        }
    ]


def test_get_leadership_once_per_timeline(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    make_party_leader,
    dt,
):
    stint = make_party_leader(
        test_person_one,
        majority_party,
        [default_timeline, alternate_timeline],
        dt(2010),
        dt(2030),
    )

    response = admin_client.get(_detail_url(test_person_one.id))

    start, end = "2010-01-01T00:00:00Z", "2030-01-01T00:00:00Z"
    fields = itemgetter("id", "timelineId", "timeline", "validFrom", "validTo")
    assert [fields(entry) for entry in response.json()["leaderOf"]] == [
        (stint.id, default_timeline.id, "default", start, end),
        (stint.id, alternate_timeline.id, "alternate", start, end),
    ]


def test_get_includes_past_leadership(
    admin_client, test_person_one, majority_party, make_party_leader, dt
):
    past = make_party_leader(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )

    response = admin_client.get(_detail_url(test_person_one.id))

    assert [stint["id"] for stint in response.json()["leaderOf"]] == [past.id]


def test_get_shows_only_the_requested_person(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_leader,
):
    own = make_party_leader(test_person_one, majority_party)
    make_party_leader(test_person_two, majority_party)

    response = admin_client.get(_detail_url(test_person_one.id))

    assert [stint["id"] for stint in response.json()["leaderOf"]] == [own.id]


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
    user_client, user_person, user_party, make_party_leader
):
    make_party_leader(user_person, user_party)

    response = user_client.get(_detail_url(user_person.id))

    assert response.status_code == 200


def test_regular_user_gets_another_users_person_403(
    user_client, test_person_one, majority_party, make_party_leader
):
    make_party_leader(test_person_one, majority_party)

    response = user_client.get(_detail_url(test_person_one.id))

    assert response.status_code == 403


def test_superuser_gets_another_users_person(
    admin_client, user_person, user_party, make_party_leader
):
    make_party_leader(user_person, user_party)

    response = admin_client.get(_detail_url(user_person.id))

    assert response.status_code == 200
