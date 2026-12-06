import pytest
from django.http import HttpResponse
from django.urls import reverse

from common.models import Person

pytestmark = pytest.mark.django_db


def _post(client, **body) -> HttpResponse:
    url = reverse("office-holding-list")
    return client.post(url, body, content_type="application/json")


def _delete_office(client, person_id: int | str, office_id: int | str) -> HttpResponse:
    url = reverse("office-holding-destroy-office", args=[person_id, office_id])
    return client.delete(url)


def _office_ids(person: Person) -> list[int]:
    return list(person.office_spans.values_list("id", flat=True))


def test_delete_office_returns_204_without_body(
    admin_client, test_person_one, government, make_office_body, read_offices
):
    added = _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )
    [office] = read_offices(added)

    response = _delete_office(admin_client, test_person_one.id, office["id"])

    assert response.status_code == 204
    assert response.content == b""


def test_delete_office_keeps_other_offices_of_person(
    admin_client,
    test_person_one,
    government,
    parliament,
    make_office_body,
    read_offices,
):
    added = _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government), make_office_body(parliament)],
    )
    deleted, kept = read_offices(added)

    _delete_office(admin_client, test_person_one.id, deleted["id"])

    assert _office_ids(test_person_one) == [kept["id"]]


def test_delete_office_of_another_person_404(
    admin_client,
    test_person_one,
    test_person_two,
    court,
    make_office_body,
    read_offices,
):
    added = _post(
        admin_client, personId=test_person_two.id, offices=[make_office_body(court)]
    )
    [office] = read_offices(added)

    response = _delete_office(admin_client, test_person_one.id, office["id"])

    assert response.status_code == 404
    assert _office_ids(test_person_two) == [office["id"]]


def test_delete_office_of_only_head_of_government_204(
    admin_client, test_person_one, government, make_office_body, read_offices
):
    added = _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government, isHead=True)],
    )
    [office] = read_offices(added)

    response = _delete_office(admin_client, test_person_one.id, office["id"])

    assert response.status_code == 204


@pytest.mark.parametrize("person_id", [0, "abc"], ids=["unknown", "not-a-number"])
def test_delete_office_person_not_found_404(
    admin_client, test_person_one, government, make_office_body, read_offices, person_id
):
    added = _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )
    [office] = read_offices(added)

    response = _delete_office(admin_client, person_id, office["id"])

    assert response.status_code == 404


@pytest.mark.parametrize("office_id", [0, "abc"], ids=["unknown", "not-a-number"])
def test_delete_office_not_found_404(admin_client, test_person_one, office_id):
    response = _delete_office(admin_client, test_person_one.id, office_id)

    assert response.status_code == 404


def test_delete_office_anonymous_401(client, test_person_one):
    response = _delete_office(client, test_person_one.id, 1)

    assert response.status_code == 401


def test_delete_office_regular_user_another_users_person_403(
    admin_client,
    user_client,
    test_person_one,
    government,
    make_office_body,
    read_offices,
):
    added = _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )
    [office] = read_offices(added)

    response = _delete_office(user_client, test_person_one.id, office["id"])

    assert response.status_code == 403
    assert _office_ids(test_person_one) == [office["id"]]


def test_delete_office_regular_user_own_person_204(
    user_client, user_person, user_cabinet, make_office_body, read_offices
):
    added = _post(
        user_client, personId=user_person.id, offices=[make_office_body(user_cabinet)]
    )
    [office] = read_offices(added)

    response = _delete_office(user_client, user_person.id, office["id"])

    assert response.status_code == 204
