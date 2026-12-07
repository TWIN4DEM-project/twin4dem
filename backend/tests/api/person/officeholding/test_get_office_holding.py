import pytest
from django.urls import reverse

from common.models import Person

pytestmark = pytest.mark.django_db


def _detail_url(pk: int | str) -> str:
    return reverse("office-holding-detail", args=[pk])


def _offices(client, person: Person) -> list[tuple[int, str]]:
    [holder] = client.get(_detail_url(person.id)).json()
    return [(office["id"], office["timeline"]) for office in holder["offices"]]


def test_get_person_with_one_office(
    admin_client, test_person_one, government, assign_office
):
    office = assign_office(
        test_person_one, government, 2020, role="prime minister", is_head=True
    )

    response = admin_client.get(_detail_url(test_person_one.id))

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": test_person_one.id,
            "name": "First Person",
            "offices": [
                {
                    "id": office.id,
                    "timeline": "*",
                    "role": "prime minister",
                    "isHead": True,
                    "institutionId": government.id,
                }
            ],
        }
    ]


def test_get_past_current_and_future_offices(
    admin_client, test_person_one, government, assign_office
):
    past = assign_office(test_person_one, government, 2000, 2010)
    current = assign_office(test_person_one, government, 2010, 2999)
    future = assign_office(test_person_one, government, 2999)

    assert _offices(admin_client, test_person_one) == [
        (past.id, "*"),
        (current.id, "*"),
        (future.id, "*"),
    ]


def test_get_office_on_two_timelines_one_entry_per_timeline(
    admin_client,
    test_person_one,
    government,
    default_timeline,
    alternate_timeline,
    assign_office,
):
    office = assign_office(
        test_person_one, government, timelines=[default_timeline, alternate_timeline]
    )

    assert _offices(admin_client, test_person_one) == [
        (office.id, "default"),
        (office.id, "alternate"),
    ]


def test_get_offices_in_all_three_branches(
    admin_client, test_person_one, government, parliament, court, assign_office
):
    assign_office(test_person_one, government, 2000, 2010)
    assign_office(test_person_one, parliament, 2010, 2020)
    assign_office(test_person_one, court, 2020)

    [person] = admin_client.get(_detail_url(test_person_one.id)).json()

    institutions = [office["institutionId"] for office in person["offices"]]
    assert institutions == [government.id, parliament.id, court.id]


def test_get_person_without_offices_404(admin_client, test_person_one):
    response = admin_client.get(_detail_url(test_person_one.id))

    assert response.status_code == 404


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_unknown_person_404(admin_client, method):
    send_request = getattr(admin_client, method)
    response = send_request(_detail_url(0))

    assert response.status_code == 404


def test_get_non_numeric_id_404(admin_client):
    response = admin_client.get(_detail_url("abc"))

    assert response.status_code == 404
    assert response.json() == {"detail": "Not found."}


def test_head_success_without_body(
    admin_client, test_person_one, government, assign_office
):
    assign_office(test_person_one, government)

    response = admin_client.head(_detail_url(test_person_one.id))

    assert response.status_code == 200
    assert response.content == b""


def test_get_queries_do_not_grow_with_offices(
    admin_client,
    test_person_one,
    government,
    parliament,
    court,
    alternate_timeline,
    assign_office,
    count_queries,
):
    assign_office(test_person_one, government, 2000, 2005)
    one_office = count_queries(admin_client, _detail_url(test_person_one.id))
    assign_office(test_person_one, parliament, 2005, 2010)
    assign_office(test_person_one, court, 2010, timelines=[alternate_timeline])

    assert count_queries(admin_client, _detail_url(test_person_one.id)) == one_office


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_anonymous_unauthorized(
    client, test_person_one, government, method, assign_office
):
    assign_office(test_person_one, government)

    send_request = getattr(client, method)
    response = send_request(_detail_url(test_person_one.id))

    assert response.status_code == 401


def test_get_own_person(user_client, user_person, user_cabinet, assign_office):
    assign_office(user_person, user_cabinet)

    response = user_client.get(_detail_url(user_person.id))

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [user_person.id]


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_other_users_person_forbidden(
    user_client, test_person_one, government, method, assign_office
):
    assign_office(test_person_one, government)

    send_request = getattr(user_client, method)
    response = send_request(_detail_url(test_person_one.id))

    assert response.status_code == 403


def test_superuser_gets_other_users_person(
    admin_client, user_person, user_cabinet, assign_office
):
    assign_office(user_person, user_cabinet)

    response = admin_client.get(_detail_url(user_person.id))

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [user_person.id]
