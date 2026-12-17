from collections.abc import Callable

import pytest
from django.http import HttpResponse
from django.urls import reverse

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


@pytest.fixture
def valid_membership(make_party_member, test_person_one, majority_party):
    return make_party_member(test_person_one, majority_party)


@pytest.mark.parametrize("fields", [{}, {"timelineIds": None}], ids=["omitted", "null"])
def test_create_stint_on_all_timelines(
    admin_client,
    test_person_one,
    majority_party,
    post,
    fields,
    make_stint_body,
    valid_membership,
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
    valid_membership,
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
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    valid_membership,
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
    valid_membership,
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
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    valid_membership,
):
    for year in (2000, 2010):
        response = post(
            admin_client,
            test_person_one.id,
            make_stint_body(
                majority_party,
                validFrom=dt(year).isoformat(),
                validTo=dt(year + 10).isoformat(),
            ),
        )

        assert response.status_code == 201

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
    valid_membership,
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
    admin_client,
    test_person_one,
    majority_party,
    post,
    make_stint_body,
    valid_membership,
):
    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
        make_stint_body(majority_party),
    )

    assert response.status_code == 409


def test_create_conflicting_request_saves_nothing(
    admin_client,
    test_person_one,
    majority_party,
    post,
    make_stint_body,
    valid_membership,
):
    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
        make_stint_body(majority_party),
    )

    assert response.status_code == 409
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
    user_client,
    user_person,
    user_party,
    post,
    make_stint_body,
    make_party_member,
):
    make_party_member(user_person, user_party)

    response = post(user_client, user_person.id, make_stint_body(user_party))

    assert response.status_code == 201


def test_create_stint_without_membership_409(
    admin_client,
    test_person_one,
    majority_party,
    post,
    make_stint_body,
):
    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
    )

    assert response.status_code == 409
    assert response.json() == {
        "personId": test_person_one.id,
        "message": (
            "The person must be a valid member of the party "
            "on all applicable timelines throughout the "
            "entire leadership stint."
        ),
    }
    assert not test_person_one.leadership_stints.exists()


def test_create_stint_with_valid_membership_201(
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    make_party_member,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2030),
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(2010).isoformat(),
            validTo=dt(2020).isoformat(),
        ),
    )

    assert response.status_code == 201
    assert test_person_one.leadership_stints.count() == 1


@pytest.mark.parametrize(
    "membership_start, membership_end",
    [
        (2015, 2030),
        (2000, 2015),
        (2000, 2010),
        (2020, 2030),
    ],
    ids=[
        "membership_starts_too_late",
        "membership_ends_too_early",
        "membership_ends_at_leadership_start",
        "membership_starts_at_leadership_end",
    ],
)
def test_create_stint_without_full_membership_coverage_409(
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    make_party_member,
    membership_start,
    membership_end,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(membership_start),
        valid_to=dt(membership_end),
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(2010).isoformat(),
            validTo=dt(2020).isoformat(),
        ),
    )

    assert response.status_code == 409
    assert not test_person_one.leadership_stints.exists()


@pytest.mark.parametrize(
    "covers_all_timelines, expected_status",
    [(True, 201), (False, 409)],
    ids=["all_timelines", "partial_timelines"],
)
def test_create_stint_membership_on_multiple_timelines(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    post,
    make_stint_body,
    make_party_member,
    covers_all_timelines,
    expected_status,
):
    timelines = [default_timeline]

    if covers_all_timelines:
        timelines.append(alternate_timeline)

    make_party_member(
        test_person_one,
        majority_party,
        timelines=timelines,
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            timelineIds=[
                default_timeline.id,
                alternate_timeline.id,
            ],
        ),
    )

    assert response.status_code == expected_status

    if expected_status == 409:
        assert not test_person_one.leadership_stints.exists()


@pytest.mark.parametrize(
    "global_membership, expected_status",
    [(True, 201), (False, 409)],
    ids=["global_membership", "specific_membership"],
)
def test_create_stint_with_null_timeline(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    post,
    make_stint_body,
    make_party_member,
    global_membership,
    expected_status,
):
    timelines = [] if global_membership else [default_timeline]

    make_party_member(
        test_person_one,
        majority_party,
        timelines=timelines,
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            timelineIds=None,
        ),
    )

    assert response.status_code == expected_status

    if expected_status == 409:
        assert not test_person_one.leadership_stints.exists()


@pytest.mark.parametrize(
    "membership_start, membership_end, "
    "leadership_start, leadership_end, expected_status",
    [
        (2000, None, 2010, 2020, 201),
        (2000, None, 2010, None, 201),
        (2000, 2030, 2010, None, 409),
        (None, 2030, None, 2020, 201),
        (2000, 2030, None, 2020, 409),
        (None, None, None, None, 201),
        (2010, 2020, 2010, 2020, 201),
    ],
    ids=[
        "open_ended_membership",
        "both_open_ended",
        "finite_membership_open_leadership",
        "both_unbounded_start",
        "bounded_membership_unbounded_start",
        "fully_unbounded",
        "equal_intervals",
    ],
)
def test_create_stint_open_intervals(
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    make_party_member,
    membership_start,
    membership_end,
    leadership_start,
    leadership_end,
    expected_status,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=(dt(membership_start) if membership_start is not None else None),
        valid_to=(dt(membership_end) if membership_end is not None else None),
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=(
                dt(leadership_start).isoformat()
                if leadership_start is not None
                else None
            ),
            validTo=(
                dt(leadership_end).isoformat() if leadership_end is not None else None
            ),
        ),
    )

    assert response.status_code == expected_status

    if expected_status == 409:
        assert not test_person_one.leadership_stints.exists()


def test_create_stint_with_membership_on_separate_timelines_201(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    post,
    make_stint_body,
    make_party_member,
):
    make_party_member(
        test_person_one,
        majority_party,
        timelines=[default_timeline],
    )

    make_party_member(
        test_person_one,
        majority_party,
        timelines=[alternate_timeline],
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            timelineIds=[default_timeline.id, alternate_timeline.id],
        ),
    )

    assert response.status_code == 201


def test_create_stints_with_invalid_membership_saves_nothing(
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    make_party_member,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2020),
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(2005).isoformat(),
            validTo=dt(2010).isoformat(),
        ),
        make_stint_body(
            majority_party,
            validFrom=dt(2020).isoformat(),
            validTo=dt(2030).isoformat(),
        ),
    )

    assert response.status_code == 409
    assert not test_person_one.leadership_stints.exists()
    assert not PartyLeadership.objects.filter(person=test_person_one).exists()


@pytest.mark.parametrize(
    "second_membership_start, expected_status",
    [(2010, 201), (2011, 409)],
    ids=["contiguous_memberships", "gap_between_memberships"],
)
def test_create_stint_with_consecutive_memberships(
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    make_party_member,
    second_membership_start,
    expected_status,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2010),
    )
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(second_membership_start),
        valid_to=dt(2020),
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(2005).isoformat(),
            validTo=dt(2015).isoformat(),
        ),
    )

    assert response.status_code == expected_status
    if expected_status == 201:
        assert test_person_one.leadership_stints.count() == 1
    else:
        assert not test_person_one.leadership_stints.exists()


@pytest.mark.parametrize(
    "same_timelines, expected_status",
    [(True, 201), (False, 409)],
    ids=["continuous_on_all_timelines", "split_across_timelines"],
)
def test_create_stint_with_consecutive_memberships_on_timelines(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    post,
    dt,
    make_stint_body,
    make_party_member,
    same_timelines,
    expected_status,
):
    timelines = [default_timeline, alternate_timeline]

    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2010),
        timelines=timelines if same_timelines else [default_timeline],
    )
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2010),
        valid_to=dt(2020),
        timelines=timelines if same_timelines else [alternate_timeline],
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(2005).isoformat(),
            validTo=dt(2015).isoformat(),
            timelineIds=[default_timeline.id, alternate_timeline.id],
        ),
    )

    assert response.status_code == expected_status
    if expected_status == 201:
        assert test_person_one.leadership_stints.count() == 1
    else:
        assert not test_person_one.leadership_stints.exists()


def test_create_stint_with_unbounded_consecutive_memberships(
    admin_client,
    test_person_one,
    majority_party,
    post,
    dt,
    make_stint_body,
    make_party_member,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=None,
        valid_to=dt(2010),
    )
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2010),
        valid_to=None,
    )

    response = post(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party, validFrom=None, validTo=None),
    )

    assert response.status_code == 201
    assert test_person_one.leadership_stints.count() == 1
