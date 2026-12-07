import pytest
from django.http import HttpResponse
from django.urls import reverse

pytestmark = pytest.mark.django_db


def _put(client, person_id: int | str, **body) -> HttpResponse:
    url = reverse("office-holding-detail", args=[person_id])
    return client.put(url, body, content_type="application/json")


def test_update_replaces_offices_202(
    admin_client,
    test_person_one,
    government,
    parliament,
    make_office_body,
    read_offices,
):
    _put(admin_client, test_person_one.id, offices=[make_office_body(government)])

    response = _put(
        admin_client, test_person_one.id, offices=[make_office_body(parliament)]
    )

    assert response.status_code == 202
    [office] = read_offices(response)
    assert office["institutionId"] == parliament.id


def test_update_edits_role_and_head(
    admin_client, test_person_one, government, make_office_body, read_offices
):
    _put(
        admin_client,
        test_person_one.id,
        offices=[make_office_body(government, role="Minister")],
    )

    response = _put(
        admin_client,
        test_person_one.id,
        offices=[make_office_body(government, role="Prime Minister", isHead=True)],
    )

    [office] = read_offices(response)
    assert (office["role"], office["isHead"]) == ("Prime Minister", True)


def test_update_edits_dates(
    admin_client, test_person_one, government, dt, make_office_body
):
    _put(
        admin_client,
        test_person_one.id,
        offices=[
            make_office_body(
                government, validFrom=dt(2000).isoformat(), validTo=dt(2010).isoformat()
            )
        ],
    )

    _put(
        admin_client,
        test_person_one.id,
        offices=[
            make_office_body(
                government, validFrom=dt(2010).isoformat(), validTo=dt(2020).isoformat()
            )
        ],
    )

    span = test_person_one.office_spans.get()
    assert (span.valid_from, span.valid_to) == (dt(2010), dt(2020))


def test_update_moves_office_to_one_timeline(
    admin_client,
    test_person_one,
    government,
    default_timeline,
    make_office_body,
    read_offices,
):
    _put(admin_client, test_person_one.id, offices=[make_office_body(government)])

    response = _put(
        admin_client,
        test_person_one.id,
        offices=[make_office_body(government, timelineIds=[default_timeline.id])],
    )

    [office] = read_offices(response)
    assert office["timeline"] == "default"


def test_update_keeps_offices_of_other_people(
    admin_client,
    test_person_one,
    test_person_two,
    government,
    court,
    make_office_body,
    saved_office_ids,
):
    _put(admin_client, test_person_two.id, offices=[make_office_body(court)])
    offices_of_person_two = saved_office_ids(test_person_two)

    _put(admin_client, test_person_one.id, offices=[make_office_body(government)])

    assert saved_office_ids(test_person_two) == offices_of_person_two


def test_update_person_in_url_wins_over_body(
    admin_client, test_person_one, test_person_two, government, make_office_body
):
    _put(
        admin_client,
        test_person_one.id,
        personId=test_person_two.id,
        offices=[make_office_body(government)],
    )

    assert test_person_one.office_spans.exists()
    assert not test_person_two.office_spans.exists()


def test_update_two_heads_of_one_institution(
    admin_client, test_person_one, test_person_two, government, make_office_body
):
    _put(
        admin_client,
        test_person_one.id,
        offices=[make_office_body(government, isHead=True)],
    )

    response = _put(
        admin_client,
        test_person_two.id,
        offices=[make_office_body(government, isHead=True)],
    )

    assert response.status_code == 202


def test_update_person_without_offices_202(
    admin_client, test_person_one, government, make_office_body
):
    response = _put(
        admin_client, test_person_one.id, offices=[make_office_body(government)]
    )

    assert response.status_code == 202


def test_update_response_equals_get(
    admin_client,
    test_person_one,
    government,
    parliament,
    default_timeline,
    make_office_body,
):
    response = _put(
        admin_client,
        test_person_one.id,
        offices=[
            make_office_body(government, role="Prime Minister", isHead=True),
            make_office_body(parliament, timelineIds=[default_timeline.id]),
        ],
    )

    detail = admin_client.get(
        reverse("office-holding-detail", args=[test_person_one.id])
    )
    assert response.json() == detail.json()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            {"offices": [{"institutionId": 0}]},
            'Invalid pk "0" - object does not exist.',
        ),
        ({"offices": []}, "This list may not be empty."),
        ({}, "This field is required."),
    ],
    ids=["invalid", "empty", "missing"],
)
def test_update_rejected_request_keeps_previous_offices_400(
    admin_client,
    test_person_one,
    government,
    make_office_body,
    body,
    message,
    saved_office_ids,
):
    _put(admin_client, test_person_one.id, offices=[make_office_body(government)])
    previous_offices = saved_office_ids(test_person_one)

    response = _put(admin_client, test_person_one.id, **body)

    assert response.status_code == 400
    assert response.json() == {"personId": test_person_one.id, "message": message}
    assert saved_office_ids(test_person_one) == previous_offices


@pytest.mark.parametrize("person_id", [0, "abc"], ids=["unknown", "not-a-number"])
def test_update_person_not_found_404(
    admin_client, government, make_office_body, person_id
):
    response = _put(admin_client, person_id, offices=[make_office_body(government)])

    assert response.status_code == 404


def test_update_anonymous_401(client, test_person_one, government, make_office_body):
    response = _put(client, test_person_one.id, offices=[make_office_body(government)])

    assert response.status_code == 401


def test_update_regular_user_another_users_person_403(
    admin_client,
    user_client,
    test_person_one,
    government,
    user_cabinet,
    make_office_body,
    saved_office_ids,
):
    _put(admin_client, test_person_one.id, offices=[make_office_body(government)])
    previous_offices = saved_office_ids(test_person_one)

    response = _put(
        user_client, test_person_one.id, offices=[make_office_body(user_cabinet)]
    )

    assert response.status_code == 403
    assert saved_office_ids(test_person_one) == previous_offices


def test_update_regular_user_own_person_202(
    user_client, user_person, user_cabinet, make_office_body
):
    response = _put(
        user_client, user_person.id, offices=[make_office_body(user_cabinet)]
    )

    assert response.status_code == 202
