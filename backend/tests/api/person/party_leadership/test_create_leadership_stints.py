from collections.abc import Callable
from django.http import HttpResponse
from django.urls import reverse

import pytest

from common.models import PartyLeadership, VirtualTimeline

pytestmark = pytest.mark.django_db


@pytest.fixture
def post() -> Callable[..., HttpResponse]:
    def _(client, person_id, *stints) -> HttpResponse:
        url = reverse("party-leadership-list")
        body = {}
        if person_id is not None:
            body["personId"] = person_id
        if len(stints) > 0:
            body["stints"] = list(stints)
        return client.post(url, body, content_type="application/json")

    return _


@pytest.mark.parametrize("fields", [{}, {"timelineIds": None}], ids=["omitted", "null"])
def test_create_stint_on_all_timelines(
    admin_client, test_person_one, majority_party, post, fields, make_stint_body
):
    actual = post(
        admin_client, test_person_one.id, make_stint_body(majority_party, **fields)
    ).json()

    [row] = actual["leaderOf"]
    assert (row["timelineId"], row["timeline"]) == (None, "*")


def test_create_stint_on_timelines(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    post,
    make_stint_body,
):
    actual = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party, timelineIds=[default_timeline.id, alternate_timeline.id]
        ),
    ).json()

    assert [row["timeline"] for row in actual["leaderOf"]] == [
        "default",
        "alternate",
    ]


def test_create_bounded_stint(
    admin_client, test_person_one, majority_party, post, dt, make_stint_body
):
    actual = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party, validFrom=dt(2010).isoformat(), validTo=dt(2020).isoformat()
        ),
    ).json()
    [row] = actual["leaderOf"]

    assert (row["validFrom"], row["validTo"]) == (
        "2010-01-01T00:00:00Z",
        "2020-01-01T00:00:00Z",
    )


def test_create_returns_all_stints_of_the_person(
    admin_client,
    test_person_one,
    majority_party,
    make_party_leader,
    post,
    dt,
    make_stint_body,
):
    existing = make_party_leader(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )

    actual = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party, validFrom=dt(2010).isoformat()),
    ).json()

    created = test_person_one.leadership_stints.exclude(pk=existing.pk).get()
    assert [row["id"] for row in actual["leaderOf"]] == [
        existing.id,
        created.id,
    ]


def test_create_two_requests_share_one_leadership_record(
    admin_client, test_person_one, majority_party, post, dt, make_stint_body
):
    for year in (2000, 2010):
        post(
            admin_client,
            test_person_one.id,
            make_stint_body(
                majority_party,
                validFrom=dt(year).isoformat(),
                validTo=dt(year + 10).isoformat(),
            ),
        )

    assert PartyLeadership.objects.filter(person=test_person_one).count() == 1


def test_create_inexistent_person_returns_404(
    admin_client, majority_party, post, dt, make_stint_body
):
    response = post(admin_client, -1, make_stint_body(majority_party))

    assert response.status_code == 404


def test_create_missing_person_returns_400(
    admin_client, majority_party, post, dt, make_stint_body
):
    response = post(admin_client, None, make_stint_body(majority_party))

    assert response.status_code == 404


def test_create_overlapping_stint_409(
    admin_client,
    test_person_one,
    majority_party,
    make_party_leader,
    post,
    dt,
    make_stint_body,
):
    make_party_leader(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party, validFrom=dt(2009).isoformat(), validTo=dt(2011).isoformat()
        ),
    )

    assert response.status_code == 409
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "'First Person' leader already occupies the time frame "
        "[2000-01-01 00:00:00+00:00, 2010-01-01 00:00:00+00:00) "
        "on all timelines.",
    }


def test_create_conflicting_stints_in_one_request_409(
    admin_client, test_person_one, majority_party, post, make_stint_body
):
    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
        make_stint_body(majority_party),
    )

    assert response.status_code == 409


def test_create_conflicting_request_saves_nothing(
    admin_client, test_person_one, majority_party, post, make_stint_body
):
    post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
        make_stint_body(majority_party),
    )

    assert not test_person_one.leadership_stints.exists()


def test_create_stint_ending_before_start_400(
    admin_client, test_person_one, majority_party, post, dt, make_stint_body
):
    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party, validFrom=dt(2020).isoformat(), validTo=dt(2010).isoformat()
        ),
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The time frame must end after it starts.",
    }


def test_create_reports_every_invalid_stint_400(
    admin_client, test_person_one, majority_party, post, dt, make_stint_body
):
    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party, validFrom=dt(2020).isoformat(), validTo=dt(2010).isoformat()
        ),
        {"partyId": 0},
    )

    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The time frame must end after it starts. "
        'Invalid pk "0" - object does not exist.',
    }


def test_create_stint_on_timeline_of_other_settings_400(
    admin_client,
    test_person_one,
    majority_party,
    test_user_settings,
    post,
    make_stint_body,
):
    timeline = VirtualTimeline.objects.get(user_settings=test_user_settings)

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party, timelineIds=[timeline.id]),
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The timelines must belong to the currently active user settings.",
    }


def test_create_empty_list_400(admin_client, test_person_one, post):
    response = post(admin_client, test_person_one.id)

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "This field is required.",
    }


def test_create_party_of_other_user_400(
    user_client, user_person, majority_party, post, make_stint_body
):
    response = post(user_client, user_person.id, make_stint_body(majority_party))

    assert response.status_code == 400
    assert response.json() == {
        "personId": user_person.id,
        "message": f'Invalid pk "{majority_party.id}" - object does not exist.',
    }


def test_create_anonymous_401(
    client, test_person_one, majority_party, post, make_stint_body
):
    response = post(client, test_person_one.id, make_stint_body(majority_party))

    assert response.status_code == 401


def test_create_unknown_person_404(admin_client, majority_party, post, make_stint_body):
    response = post(admin_client, 0, make_stint_body(majority_party))

    assert response.status_code == 404


def test_create_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, post, make_stint_body
):
    response = post(user_client, test_person_one.id, make_stint_body(majority_party))

    assert response.status_code == 403


def test_create_regular_user_own_person_201(
    user_client, user_person, user_party, post, make_stint_body
):
    response = post(user_client, user_person.id, make_stint_body(user_party))

    assert response.status_code == 201
