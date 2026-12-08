import pytest
from django.urls import reverse

from common.models import OfficeHolding, VirtualTimeline

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("fields", [{}, {"timelineIds": None}], ids=["omitted", "null"])
def test_create_office_on_all_timelines(
    admin_client,
    test_person_one,
    government,
    fields,
    make_office_body,
    read_offices,
    post,
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government, **fields)],
    )

    [office] = read_offices(response)
    assert office["timeline"] == "*"


def test_create_office_on_two_timelines(
    admin_client,
    test_person_one,
    government,
    default_timeline,
    alternate_timeline,
    make_office_body,
    read_offices,
    post,
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(
                government, timelineIds=[default_timeline.id, alternate_timeline.id]
            )
        ],
    )

    assert [office["timeline"] for office in read_offices(response)] == [
        "default",
        "alternate",
    ]


def test_create_office_with_role_and_head(
    admin_client, test_person_one, government, make_office_body, read_offices, post
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government, role="Prime Minister", isHead=True)],
    )

    [office] = read_offices(response)
    assert (office["role"], office["isHead"]) == ("Prime Minister", True)


def test_create_office_saves_dates(
    admin_client, test_person_one, government, dt, make_office_body, post
):
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(
                government, validFrom=dt(2010).isoformat(), validTo=dt(2020).isoformat()
            )
        ],
    )

    span = test_person_one.office_spans.get()
    assert (span.valid_from, span.valid_to) == (dt(2010), dt(2020))


def test_create_overlapping_offices(
    admin_client,
    test_person_one,
    government,
    parliament,
    dt,
    make_office_body,
    read_offices,
    post,
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(government, validFrom=dt(2000).isoformat()),
            make_office_body(parliament, validFrom=dt(2005).isoformat()),
        ],
    )

    assert [office["institutionId"] for office in read_offices(response)] == [
        government.id,
        parliament.id,
    ]


def test_create_sequential_offices_on_one_timeline(
    admin_client,
    test_person_one,
    government,
    parliament,
    default_timeline,
    dt,
    make_office_body,
    read_offices,
    post,
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(
                government,
                timelineIds=[default_timeline.id],
                validFrom=dt(2000).isoformat(),
                validTo=dt(2010).isoformat(),
            ),
            make_office_body(
                parliament,
                timelineIds=[default_timeline.id],
                validFrom=dt(2010).isoformat(),
                validTo=dt(2020).isoformat(),
            ),
        ],
    )

    assert [office["institutionId"] for office in read_offices(response)] == [
        government.id,
        parliament.id,
    ]


def test_create_returns_offices_of_earlier_requests(
    admin_client,
    test_person_one,
    government,
    parliament,
    make_office_body,
    read_offices,
    post,
):
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )

    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(parliament)],
    )

    assert [office["institutionId"] for office in read_offices(response)] == [
        government.id,
        parliament.id,
    ]


def test_create_two_requests_share_one_office_holding(
    admin_client, test_person_one, government, parliament, make_office_body, post
):
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(parliament)],
    )

    assert OfficeHolding.objects.filter(person=test_person_one).count() == 1


def test_create_two_people_in_one_institution(
    admin_client, test_person_one, test_person_two, government, make_office_body, post
):
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )

    response = post(
        admin_client,
        personId=test_person_two.id,
        offices=[make_office_body(government)],
    )

    assert response.status_code == 201


def test_create_offices_in_every_branch(
    admin_client,
    test_person_one,
    government,
    parliament,
    court,
    make_office_body,
    read_offices,
    post,
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(government),
            make_office_body(parliament),
            make_office_body(court),
        ],
    )

    assert [office["institutionId"] for office in read_offices(response)] == [
        government.id,
        parliament.id,
        court.id,
    ]


def test_create_two_heads_of_one_institution(
    admin_client, test_person_one, test_person_two, government, make_office_body, post
):
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government, isHead=True)],
    )

    response = post(
        admin_client,
        personId=test_person_two.id,
        offices=[make_office_body(government, isHead=True)],
    )

    assert response.status_code == 201


def test_create_response_equals_get(
    admin_client,
    test_person_one,
    government,
    parliament,
    default_timeline,
    make_office_body,
    post,
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(government, role="Prime Minister", isHead=True),
            make_office_body(parliament, timelineIds=[default_timeline.id]),
        ],
    )

    detail = admin_client.get(
        reverse("office-holding-detail", args=[test_person_one.id])
    )
    assert response.json() == detail.json()


def test_create_office_ending_before_start_400(
    admin_client, test_person_one, government, dt, make_office_body, post
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(
                government, validFrom=dt(2020).isoformat(), validTo=dt(2010).isoformat()
            )
        ],
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The time frame must end after it starts.",
    }


def test_create_unknown_institution_400(admin_client, test_person_one, post):
    response = post(
        admin_client, personId=test_person_one.id, offices=[{"institutionId": 0}]
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": 'Invalid pk "0" - object does not exist.',
    }


def test_create_institution_of_other_user_400(
    user_client, user_person, government, make_office_body, post
):
    response = post(
        user_client, personId=user_person.id, offices=[make_office_body(government)]
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": user_person.id,
        "message": f'Invalid pk "{government.id}" - object does not exist.',
    }


def test_create_office_on_timeline_of_other_settings_400(
    admin_client,
    test_person_one,
    government,
    test_user_settings,
    make_office_body,
    post,
):
    timeline = VirtualTimeline.objects.get(user_settings=test_user_settings)

    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government, timelineIds=[timeline.id])],
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The timelines must belong to the currently active user settings.",
    }


@pytest.mark.parametrize(
    ("offices", "message"),
    [({}, "This field is required."), ({"offices": []}, "This list may not be empty.")],
    ids=["missing", "empty"],
)
def test_create_without_offices_400(
    admin_client, test_person_one, offices, message, post
):
    response = post(admin_client, personId=test_person_one.id, **offices)

    assert response.status_code == 400
    assert response.json() == {"personId": test_person_one.id, "message": message}


def test_create_reports_every_invalid_office_400(
    admin_client, test_person_one, government, dt, make_office_body, post
):
    response = post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(
                government, validFrom=dt(2020).isoformat(), validTo=dt(2010).isoformat()
            ),
            {"institutionId": 0},
        ],
    )

    assert response.json() == {
        "personId": test_person_one.id,
        "message": "The time frame must end after it starts. "
        'Invalid pk "0" - object does not exist.',
    }


def test_create_person_id_not_a_number_400(
    admin_client, government, make_office_body, post
):
    response = post(
        admin_client, personId="abc", offices=[make_office_body(government)]
    )

    assert response.status_code == 400
    assert response.json() == {
        "personId": "abc",
        "message": "A valid integer is required.",
    }


def test_create_request_with_invalid_office_saves_nothing(
    admin_client, test_person_one, government, make_office_body, post
):
    post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government), {"institutionId": 0}],
    )

    assert not test_person_one.office_spans.exists()


def test_create_anonymous_401(
    client, test_person_one, government, make_office_body, post
):
    response = post(
        client, personId=test_person_one.id, offices=[make_office_body(government)]
    )

    assert response.status_code == 401


@pytest.mark.parametrize("person", [{"personId": 0}, {}], ids=["unknown", "missing"])
def test_create_person_not_found_404(
    admin_client, government, person, make_office_body, post
):
    response = post(admin_client, **person, offices=[make_office_body(government)])

    assert response.status_code == 404


def test_create_regular_user_another_users_person_403(
    user_client, test_person_one, user_cabinet, make_office_body, post
):
    response = post(
        user_client,
        personId=test_person_one.id,
        offices=[make_office_body(user_cabinet)],
    )

    assert response.status_code == 403


def test_create_regular_user_own_person_201(
    user_client, user_person, user_cabinet, make_office_body, post
):
    response = post(
        user_client, personId=user_person.id, offices=[make_office_body(user_cabinet)]
    )

    assert response.status_code == 201
