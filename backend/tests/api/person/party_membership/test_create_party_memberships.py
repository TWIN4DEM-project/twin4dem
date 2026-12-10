from django.http import HttpResponse
from django.urls import reverse

import pytest

from common.models import PartyMembership, VirtualTimeline

pytestmark = pytest.mark.django_db


def _create(client, body: dict) -> HttpResponse:
    url = reverse("party-membership-list")
    return client.post(url, body, content_type="application/json")


def test_create_returns_the_person_with_membership_periods_201(
    admin_client, test_person_one, majority_party
):
    response = _create(
        admin_client,
        {"personId": test_person_one.id, "memberOf": [{"partyId": majority_party.id}]},
    )

    membership_period = test_person_one.membership_periods.get()
    assert response.status_code == 201
    assert response.json() == {
        "id": test_person_one.id,
        "name": "First Person",
        "memberOf": [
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


@pytest.mark.parametrize("fields", [{}, {"timelineIds": None}], ids=["omitted", "null"])
def test_create_membership_period_on_all_timelines(
    admin_client, test_person_one, majority_party, fields, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party, **fields)

    actual = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    ).json()

    [row] = actual["memberOf"]
    assert (row["timelineId"], row["timeline"]) == (None, "*")


def test_create_membership_period_on_timelines(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    make_membership_period_body,
):
    membership_period = make_membership_period_body(
        majority_party, timelineIds=[default_timeline.id, alternate_timeline.id]
    )

    actual = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    ).json()

    assert [row["timeline"] for row in actual["memberOf"]] == ["default", "alternate"]


def test_create_bounded_membership_period(
    admin_client, test_person_one, majority_party, dt, make_membership_period_body
):
    membership_period = make_membership_period_body(
        majority_party, validFrom=dt(2010).isoformat(), validTo=dt(2020).isoformat()
    )

    actual = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    ).json()

    [row] = actual["memberOf"]
    assert (row["validFrom"], row["validTo"]) == (
        "2010-01-01T00:00:00Z",
        "2020-01-01T00:00:00Z",
    )


def test_create_returns_all_membership_periods_of_the_person(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    dt,
    make_membership_period_body,
):
    existing = make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    membership_period = make_membership_period_body(
        majority_party, validFrom=dt(2010).isoformat()
    )

    actual = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    ).json()

    created = test_person_one.membership_periods.exclude(pk=existing.pk).get()
    assert [row["id"] for row in actual["memberOf"]] == [existing.id, created.id]


def test_create_two_requests_share_one_membership_record(
    admin_client, test_person_one, majority_party, dt, make_membership_period_body
):
    for year in (2000, 2010):
        membership_period = make_membership_period_body(
            majority_party,
            validFrom=dt(year).isoformat(),
            validTo=dt(year + 10).isoformat(),
        )
        _create(
            admin_client,
            {"personId": test_person_one.id, "memberOf": [membership_period]},
        )

    assert PartyMembership.objects.filter(person=test_person_one).count() == 1


def test_create_missing_person_400(admin_client, majority_party):
    response = _create(admin_client, {"memberOf": [{"partyId": majority_party.id}]})

    assert response.status_code == 400
    assert response.json() == {
        "personId": None,
        "message": "This field is required.",
    }


def test_create_null_person_400(admin_client, majority_party):
    response = _create(
        admin_client, {"personId": None, "memberOf": [{"partyId": majority_party.id}]}
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": None,
        "message": "This field may not be null.",
    }


def test_create_missing_membership_periods_400(admin_client, test_person_one):
    response = _create(admin_client, {"personId": test_person_one.id})

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "This field is required.",
    }


def test_create_empty_membership_periods_400(admin_client, test_person_one):
    response = _create(admin_client, {"personId": test_person_one.id, "memberOf": []})

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "This list may not be empty.",
    }


def test_create_overlapping_membership_period_409(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    dt,
    make_membership_period_body,
):
    make_party_member(
        test_person_one, majority_party, valid_from=dt(2000), valid_to=dt(2010)
    )
    membership_period = make_membership_period_body(
        majority_party, validFrom=dt(2009).isoformat(), validTo=dt(2011).isoformat()
    )

    response = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 409
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "First Person's membership already occupies the time frame "
        "[2000-01-01 00:00:00+00:00, 2010-01-01 00:00:00+00:00) "
        "on all timelines.",
    }


def test_create_conflicting_membership_periods_in_one_request_409(
    admin_client, test_person_one, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _create(
        admin_client,
        {
            "personId": test_person_one.id,
            "memberOf": [membership_period, membership_period],
        },
    )

    assert response.status_code == 409


def test_create_conflicting_request_saves_nothing(
    admin_client, test_person_one, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    _create(
        admin_client,
        {
            "personId": test_person_one.id,
            "memberOf": [membership_period, membership_period],
        },
    )

    assert not test_person_one.membership_periods.exists()


def test_create_membership_period_ending_before_start_400(
    admin_client, test_person_one, majority_party, dt, make_membership_period_body
):
    membership_period = make_membership_period_body(
        majority_party, validFrom=dt(2020).isoformat(), validTo=dt(2010).isoformat()
    )

    response = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The time frame must end after it starts.",
    }


def test_create_reports_every_invalid_membership_period_400(
    admin_client, test_person_one, majority_party, dt, make_membership_period_body
):
    reversed_membership_period = make_membership_period_body(
        majority_party, validFrom=dt(2020).isoformat(), validTo=dt(2010).isoformat()
    )

    response = _create(
        admin_client,
        {
            "personId": test_person_one.id,
            "memberOf": [reversed_membership_period, {"partyId": 0}],
        },
    )

    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The time frame must end after it starts. "
        'Invalid pk "0" - object does not exist.',
    }


def test_create_membership_period_on_timeline_of_other_settings_400(
    admin_client,
    test_person_one,
    majority_party,
    test_user_settings,
    make_membership_period_body,
):
    timeline = VirtualTimeline.objects.get(user_settings=test_user_settings)
    membership_period = make_membership_period_body(
        majority_party, timelineIds=[timeline.id]
    )

    response = _create(
        admin_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The timelines must belong to the currently active user settings.",
    }


def test_create_party_of_other_user_400(
    user_client, user_person, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _create(
        user_client, {"personId": user_person.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": user_person.id,
        "message": f'Invalid pk "{majority_party.id}" - object does not exist.',
    }


def test_create_anonymous_401(
    client, test_person_one, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _create(
        client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 401


def test_create_unknown_person_404(
    admin_client, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _create(admin_client, {"personId": 0, "memberOf": [membership_period]})

    assert response.status_code == 404


def test_create_regular_user_another_users_person_403(
    user_client, test_person_one, majority_party, make_membership_period_body
):
    membership_period = make_membership_period_body(majority_party)

    response = _create(
        user_client, {"personId": test_person_one.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 403


def test_create_regular_user_own_person_201(
    user_client, user_person, user_party, make_membership_period_body
):
    membership_period = make_membership_period_body(user_party)

    response = _create(
        user_client, {"personId": user_person.id, "memberOf": [membership_period]}
    )

    assert response.status_code == 201
