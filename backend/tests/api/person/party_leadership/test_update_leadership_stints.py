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


@pytest.fixture
def valid_membership(make_party_member, test_person_one, majority_party):
    return make_party_member(test_person_one, majority_party)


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
    valid_membership,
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
    valid_membership,
):
    make_party_leader(test_person_one, majority_party)
    other = make_party_leader(test_person_two, majority_party)

    response = put(admin_client, test_person_one.id, make_stint_body(majority_party))

    assert response.status_code == 202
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
    valid_membership,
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
    user_client,
    user_person,
    user_party,
    put,
    make_stint_body,
    make_party_member,
):
    make_party_member(user_person, user_party)

    response = put(user_client, user_person.id, make_stint_body(user_party))

    assert response.status_code == 202


def test_update_stint_without_membership_409(
    admin_client,
    test_person_one,
    majority_party,
    put,
    make_stint_body,
):
    response = put(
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


def test_update_stint_with_valid_membership_202(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    make_party_leader,
    put,
    dt,
    make_stint_body,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2030),
    )

    old = make_party_leader(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2010),
    )

    response = put(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(2010).isoformat(),
            validTo=dt(2020).isoformat(),
        ),
    )

    assert response.status_code == 202

    [row] = response.json()["leaderOf"]

    assert row["id"] != old.id
    assert _stint_ids(test_person_one) == [row["id"]]


@pytest.mark.parametrize(
    "leadership_start, leadership_end",
    [
        (1990, 2010),
        (2010, 2030),
        (1990, 2000),
        (2020, 2030),
    ],
    ids=[
        "leadership_starts_too_early",
        "leadership_ends_too_late",
        "leadership_ends_at_membership_start",
        "leadership_starts_at_membership_end",
    ],
)
def test_update_stint_without_full_membership_coverage_409(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    make_party_leader,
    put,
    dt,
    make_stint_body,
    leadership_start,
    leadership_end,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2020),
    )

    old = make_party_leader(
        test_person_one,
        majority_party,
        valid_from=dt(2005),
        valid_to=dt(2010),
    )

    response = put(
        admin_client,
        test_person_one.id,
        make_stint_body(
            majority_party,
            validFrom=dt(leadership_start).isoformat(),
            validTo=dt(leadership_end).isoformat(),
        ),
    )

    assert response.status_code == 409
    assert _stint_ids(test_person_one) == [old.id]


@pytest.mark.parametrize(
    "covers_all_timelines, expected_status",
    [(True, 202), (False, 409)],
    ids=["all_timelines", "partial_timelines"],
)
def test_update_stint_membership_on_multiple_timelines(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    make_party_member,
    make_party_leader,
    put,
    make_stint_body,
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

    old = make_party_leader(
        test_person_one,
        majority_party,
        timelines=[default_timeline],
    )

    response = put(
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
        assert _stint_ids(test_person_one) == [old.id]
    else:
        rows = response.json()["leaderOf"]
        assert {row["timelineId"] for row in rows} == {
            default_timeline.id,
            alternate_timeline.id,
        }
        assert len(_stint_ids(test_person_one)) == 1
        assert old.id not in _stint_ids(test_person_one)


@pytest.mark.parametrize(
    "global_membership, expected_status",
    [(True, 202), (False, 409)],
    ids=["global_membership", "specific_membership"],
)
def test_update_stint_with_null_timeline(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    make_party_member,
    make_party_leader,
    put,
    make_stint_body,
    global_membership,
    expected_status,
):
    timelines = [] if global_membership else [default_timeline]

    make_party_member(
        test_person_one,
        majority_party,
        timelines=timelines,
    )

    old = make_party_leader(
        test_person_one,
        majority_party,
        timelines=[default_timeline],
    )

    response = put(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party, timelineIds=None),
    )

    assert response.status_code == expected_status

    if expected_status == 409:
        assert _stint_ids(test_person_one) == [old.id]
    else:
        [row] = response.json()["leaderOf"]
        assert (row["timelineId"], row["timeline"]) == (None, "*")


@pytest.mark.parametrize(
    "membership_start, membership_end, "
    "leadership_start, leadership_end, expected_status",
    [
        (2000, None, 2010, 2020, 202),
        (2000, None, 2010, None, 202),
        (2000, 2030, 2010, None, 409),
        (None, 2030, None, 2020, 202),
        (2000, 2030, None, 2020, 409),
        (None, None, None, None, 202),
        (2010, 2020, 2010, 2020, 202),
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
def test_update_stint_open_intervals(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    make_party_leader,
    put,
    dt,
    make_stint_body,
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

    old = make_party_leader(
        test_person_one,
        majority_party,
        valid_from=dt(2011),
        valid_to=dt(2015),
    )

    response = put(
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
        assert _stint_ids(test_person_one) == [old.id]
    else:
        assert len(_stint_ids(test_person_one)) == 1
        assert old.id not in _stint_ids(test_person_one)


def test_update_stint_with_membership_on_separate_timelines_202(
    admin_client,
    test_person_one,
    majority_party,
    default_timeline,
    alternate_timeline,
    make_party_member,
    make_party_leader,
    put,
    make_stint_body,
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

    make_party_leader(
        test_person_one,
        majority_party,
        timelines=[default_timeline],
    )

    response = put(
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

    assert response.status_code == 202


def test_update_invalid_membership_keeps_previous_stints_409(
    admin_client,
    test_person_one,
    majority_party,
    make_party_member,
    make_party_leader,
    put,
    dt,
    make_stint_body,
):
    make_party_member(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2020),
    )

    old = make_party_leader(
        test_person_one,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2005),
    )

    response = put(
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
    assert _stint_ids(test_person_one) == [old.id]

    old.refresh_from_db()

    assert old.valid_from == dt(2000)
    assert old.valid_to == dt(2005)


def test_update_stint_with_membership_of_another_person_409(
    admin_client,
    test_person_one,
    test_person_two,
    majority_party,
    make_party_member,
    put,
    make_stint_body,
):
    make_party_member(test_person_two, majority_party)

    response = put(
        admin_client,
        test_person_one.id,
        make_stint_body(majority_party),
    )

    assert response.status_code == 409
    assert not test_person_one.leadership_stints.exists()
