from datetime import UTC, datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from common.models import Institution, OfficeHolding, OfficeSpan, Person

pytestmark = pytest.mark.django_db


def _list_url() -> str:
    return reverse("office-holding-list")


def _detail_url(pk: int | str) -> str:
    return reverse("office-holding-detail", args=[pk])


def _at(year: int | None) -> datetime | None:
    return datetime(year, 1, 1, tzinfo=UTC) if year else None


def _assign_office(
    person: Person,
    institution: Institution,
    start: int | None = None,
    end: int | None = None,
    *,
    timelines=(),
    role: str | None = None,
    is_head: bool = False,
) -> OfficeSpan:
    office = OfficeHolding.objects.create(person=person)
    return OfficeSpan.objects.occupy(
        office,
        _at(start),
        _at(end),
        timelines,
        institution=institution,
        role=role,
        is_head=is_head,
    )


def _current_offices(client) -> list[tuple[int, str | None]]:
    [person] = client.get(_list_url()).json()
    return [(office["id"], office["timeline"]) for office in person["currentOffice"]]


def _offices(client, person: Person) -> list[tuple[int, str]]:
    [holder] = client.get(_detail_url(person.id)).json()
    return [(office["id"], office["timeline"]) for office in holder["offices"]]


def _count_queries(client, url: str) -> int:
    with CaptureQueriesContext(connection) as queries:
        client.get(url)
    return len(queries)


@pytest.fixture
def government() -> Institution:
    return Institution.objects.get(pk=1)


@pytest.fixture
def parliament() -> Institution:
    return Institution.objects.get(pk=2)


@pytest.fixture
def court() -> Institution:
    return Institution.objects.get(pk=3)


@pytest.fixture
def user_cabinet(user_kind) -> Institution:
    return Institution.objects.create(kind=user_kind, label="Userland cabinet", size=10)


def test_list_without_people_empty(admin_client):
    response = admin_client.get(_list_url())

    assert response.status_code == 200
    assert response.json() == []


def test_list_person_without_offices_not_listed(admin_client, test_person_one):
    response = admin_client.get(_list_url())

    assert response.json() == []


def test_list_person_with_one_office(admin_client, test_person_one, government):
    office = _assign_office(
        test_person_one, government, 2020, role="prime minister", is_head=True
    )

    response = admin_client.get(_list_url())

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": test_person_one.id,
            "name": "First Person",
            "currentOffice": [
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


def test_list_two_people_ordered_by_id(
    admin_client, test_person_one, test_person_two, government
):
    _assign_office(test_person_two, government)
    _assign_office(test_person_one, government)

    response = admin_client.get(_list_url())

    assert [person["name"] for person in response.json()] == [
        "First Person",
        "Second Person",
    ]


def test_offices_on_two_timelines_one_entry_each(
    admin_client,
    test_person_one,
    government,
    parliament,
    default_timeline,
    alternate_timeline,
):
    on_default = _assign_office(
        test_person_one, government, 2020, timelines=[default_timeline]
    )
    on_alternate = _assign_office(
        test_person_one, parliament, 2020, timelines=[alternate_timeline]
    )

    assert _current_offices(admin_client) == [
        (on_default.id, "default"),
        (on_alternate.id, "alternate"),
    ]


def test_office_on_two_timelines_one_entry_per_timeline(
    admin_client, test_person_one, government, default_timeline, alternate_timeline
):
    office = _assign_office(
        test_person_one, government, timelines=[default_timeline, alternate_timeline]
    )

    assert _current_offices(admin_client) == [
        (office.id, "default"),
        (office.id, "alternate"),
    ]


def test_office_without_dates_is_current(admin_client, test_person_one, government):
    office = _assign_office(test_person_one, government)

    assert _current_offices(admin_client) == [(office.id, "*")]


def test_person_with_past_office_not_listed(admin_client, test_person_one, government):
    _assign_office(test_person_one, government, 2000, 2010)

    response = admin_client.get(_list_url())

    assert response.json() == []


def test_person_with_future_office_not_listed(
    admin_client, test_person_one, government
):
    _assign_office(test_person_one, government, 2999)

    response = admin_client.get(_list_url())

    assert response.json() == []


def test_only_the_current_office_shown(
    admin_client, test_person_one, government, parliament
):
    _assign_office(test_person_one, parliament, 2000, 2010)
    current = _assign_office(test_person_one, government, 2010)

    assert _current_offices(admin_client) == [(current.id, "*")]


def test_offices_in_all_three_branches(admin_client, government, parliament, court):
    for institution in (government, parliament, court):
        _assign_office(
            Person.objects.create(country_id=1, name=institution.label), institution
        )

    response = admin_client.get(_list_url())

    institutions = [
        person["currentOffice"][0]["institutionId"] for person in response.json()
    ]
    assert institutions == [government.id, parliament.id, court.id]


def test_two_heads_of_one_cabinet_both_listed(
    admin_client, test_person_one, test_person_two, government
):
    _assign_office(test_person_one, government, is_head=True)
    _assign_office(test_person_two, government, is_head=True)

    response = admin_client.get(_list_url())

    heads = [person["currentOffice"][0]["isHead"] for person in response.json()]
    assert heads == [True, True]


def test_list_queries_do_not_grow_with_people(
    admin_client, test_person_one, test_person_two, government, alternate_timeline
):
    _assign_office(test_person_one, government)
    one_person = _count_queries(admin_client, _list_url())
    for person in (test_person_two, Person.objects.create(country_id=1, name="Third")):
        _assign_office(person, government, 2000, 2005)
        _assign_office(person, government, 2010, timelines=[alternate_timeline])

    assert _count_queries(admin_client, _list_url()) == one_person


def test_list_anonymous_unauthorized(client):
    response = client.get(_list_url())

    assert response.status_code == 401


def test_list_shows_only_own_people(
    user_client, test_person_one, government, user_person, user_cabinet
):
    _assign_office(test_person_one, government)
    _assign_office(user_person, user_cabinet)

    response = user_client.get(_list_url())

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [user_person.id]


def test_superuser_lists_people_of_all_users(
    admin_client, test_person_one, government, user_person, user_cabinet
):
    _assign_office(test_person_one, government)
    _assign_office(user_person, user_cabinet)

    response = admin_client.get(_list_url())

    assert [person["id"] for person in response.json()] == [
        test_person_one.id,
        user_person.id,
    ]


def test_list_filtered_by_person(
    admin_client, test_person_one, test_person_two, government
):
    _assign_office(test_person_one, government)
    _assign_office(test_person_two, government)

    response = admin_client.get(_list_url(), {"person": test_person_two.id})

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [test_person_two.id]


def test_list_filtered_by_other_users_person_empty(
    user_client, test_person_one, government
):
    _assign_office(test_person_one, government)

    response = user_client.get(_list_url(), {"person": test_person_one.id})

    assert response.json() == []


def test_list_filtered_by_institution_shows_its_current_holders(
    admin_client, test_person_one, test_person_two, government, parliament
):
    _assign_office(test_person_one, government)
    _assign_office(test_person_two, parliament)

    response = admin_client.get(_list_url(), {"institution": parliament.id})

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [test_person_two.id]


def test_list_filtered_by_institution_shows_only_its_offices(
    admin_client,
    test_person_one,
    government,
    parliament,
    default_timeline,
    alternate_timeline,
):
    _assign_office(test_person_one, government, timelines=[default_timeline])
    in_parliament = _assign_office(
        test_person_one, parliament, timelines=[alternate_timeline]
    )

    response = admin_client.get(_list_url(), {"institution": parliament.id})

    [person] = response.json()
    assert [office["id"] for office in person["currentOffice"]] == [in_parliament.id]


def test_list_filtered_by_institution_excludes_past_holders(
    admin_client, test_person_one, government, parliament
):
    _assign_office(test_person_one, parliament, 2000, 2010)
    _assign_office(test_person_one, government, 2010)

    response = admin_client.get(_list_url(), {"institution": parliament.id})

    assert response.json() == []


@pytest.mark.parametrize(
    "query, errors",
    [
        ({"person": "John"}, {"person": ["A valid integer is required."]}),
        ({"institution": "cabinet"}, {"institution": ["A valid integer is required."]}),
    ],
)
def test_list_invalid_filter_400(admin_client, query, errors):
    response = admin_client.get(_list_url(), query)

    assert response.status_code == 400
    assert response.json() == errors


def test_get_person_with_one_office(admin_client, test_person_one, government):
    office = _assign_office(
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


def test_get_past_current_and_future_offices(admin_client, test_person_one, government):
    past = _assign_office(test_person_one, government, 2000, 2010)
    current = _assign_office(test_person_one, government, 2010, 2999)
    future = _assign_office(test_person_one, government, 2999)

    assert _offices(admin_client, test_person_one) == [
        (past.id, "*"),
        (current.id, "*"),
        (future.id, "*"),
    ]


def test_get_office_on_two_timelines_one_entry_per_timeline(
    admin_client, test_person_one, government, default_timeline, alternate_timeline
):
    office = _assign_office(
        test_person_one, government, timelines=[default_timeline, alternate_timeline]
    )

    assert _offices(admin_client, test_person_one) == [
        (office.id, "default"),
        (office.id, "alternate"),
    ]


def test_get_offices_in_all_three_branches(
    admin_client, test_person_one, government, parliament, court
):
    _assign_office(test_person_one, government, 2000, 2010)
    _assign_office(test_person_one, parliament, 2010, 2020)
    _assign_office(test_person_one, court, 2020)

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


def test_head_success_without_body(admin_client, test_person_one, government):
    _assign_office(test_person_one, government)

    response = admin_client.head(_detail_url(test_person_one.id))

    assert response.status_code == 200
    assert response.content == b""


def test_get_queries_do_not_grow_with_offices(
    admin_client, test_person_one, government, parliament, court, alternate_timeline
):
    _assign_office(test_person_one, government, 2000, 2005)
    one_office = _count_queries(admin_client, _detail_url(test_person_one.id))
    _assign_office(test_person_one, parliament, 2005, 2010)
    _assign_office(test_person_one, court, 2010, timelines=[alternate_timeline])

    assert _count_queries(admin_client, _detail_url(test_person_one.id)) == one_office


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_anonymous_unauthorized(client, test_person_one, government, method):
    _assign_office(test_person_one, government)

    send_request = getattr(client, method)
    response = send_request(_detail_url(test_person_one.id))

    assert response.status_code == 401


def test_get_own_person(user_client, user_person, user_cabinet):
    _assign_office(user_person, user_cabinet)

    response = user_client.get(_detail_url(user_person.id))

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [user_person.id]


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_other_users_person_forbidden(
    user_client, test_person_one, government, method
):
    _assign_office(test_person_one, government)

    send_request = getattr(user_client, method)
    response = send_request(_detail_url(test_person_one.id))

    assert response.status_code == 403


def test_superuser_gets_other_users_person(admin_client, user_person, user_cabinet):
    _assign_office(user_person, user_cabinet)

    response = admin_client.get(_detail_url(user_person.id))

    assert response.status_code == 200
    assert [person["id"] for person in response.json()] == [user_person.id]
