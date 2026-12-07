import pytest
from django.http import HttpResponse
from django.urls import reverse

from common.models import Person

pytestmark = pytest.mark.django_db


def _post(client, **body) -> HttpResponse:
    url = reverse("office-holding-list")
    return client.post(url, body, content_type="application/json")


def _delete(client, person_id: int | str) -> HttpResponse:
    return client.delete(reverse("office-holding-detail", args=[person_id]))


def test_delete_returns_204_without_body(
    admin_client, test_person_one, government, make_office_body
):
    _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )

    response = _delete(admin_client, test_person_one.id)

    assert response.status_code == 204
    assert response.content == b""


def test_delete_removes_offices_on_every_timeline(
    admin_client,
    test_person_one,
    government,
    parliament,
    default_timeline,
    make_office_body,
):
    _post(
        admin_client,
        personId=test_person_one.id,
        offices=[
            make_office_body(government),
            make_office_body(parliament, timelineIds=[default_timeline.id]),
        ],
    )

    _delete(admin_client, test_person_one.id)

    assert not test_person_one.office_spans.exists()


def test_delete_keeps_offices_of_other_people(
    admin_client, test_person_one, test_person_two, government, court, make_office_body
):
    _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )
    _post(admin_client, personId=test_person_two.id, offices=[make_office_body(court)])

    _delete(admin_client, test_person_one.id)

    assert test_person_two.office_spans.exists()


def test_delete_keeps_person(
    admin_client, test_person_one, government, make_office_body
):
    _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )

    _delete(admin_client, test_person_one.id)

    assert Person.objects.filter(pk=test_person_one.id).exists()


def test_delete_person_without_offices_204(admin_client, test_person_one):
    response = _delete(admin_client, test_person_one.id)

    assert response.status_code == 204


def test_delete_only_head_of_government_204(
    admin_client, test_person_one, government, make_office_body
):
    _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government, isHead=True)],
    )

    response = _delete(admin_client, test_person_one.id)

    assert response.status_code == 204


@pytest.mark.parametrize("person_id", [0, "abc"], ids=["unknown", "not-a-number"])
def test_delete_person_not_found_404(admin_client, person_id):
    response = _delete(admin_client, person_id)

    assert response.status_code == 404


def test_delete_anonymous_401(client, test_person_one):
    response = _delete(client, test_person_one.id)

    assert response.status_code == 401


def test_delete_regular_user_another_users_person_403(
    admin_client, user_client, test_person_one, government, make_office_body
):
    _post(
        admin_client,
        personId=test_person_one.id,
        offices=[make_office_body(government)],
    )

    response = _delete(user_client, test_person_one.id)

    assert response.status_code == 403
    assert test_person_one.office_spans.exists()


def test_delete_regular_user_own_person_204(
    user_client, user_person, user_cabinet, make_office_body
):
    _post(
        user_client, personId=user_person.id, offices=[make_office_body(user_cabinet)]
    )

    response = _delete(user_client, user_person.id)

    assert response.status_code == 204
