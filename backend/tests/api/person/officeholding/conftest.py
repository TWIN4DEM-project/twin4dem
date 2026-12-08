from collections.abc import Callable
from datetime import datetime

import pytest
from django.db import connection
from django.http import HttpResponse
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from common.models import Institution, OfficeHolding, OfficeSpan, Person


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


@pytest.fixture
def assign_office(dt: Callable[..., datetime]) -> Callable[..., OfficeSpan]:
    def _(
        person: Person,
        institution: Institution,
        start: int | None = None,
        end: int | None = None,
        *,
        timelines=(),
        role: str | None = None,
        is_head: bool = False,
    ) -> OfficeSpan:
        """An office saved without the API, where ``start`` and ``end`` are years."""

        office, _ = OfficeHolding.objects.get_or_create(person=person)
        return OfficeSpan.objects.occupy(
            office,
            dt(start) if start else None,
            dt(end) if end else None,
            timelines,
            institution=institution,
            role=role,
            is_head=is_head,
        )

    return _


@pytest.fixture
def post() -> Callable[..., HttpResponse]:
    def _(client, **body) -> HttpResponse:
        url = reverse("office-holding-list")
        return client.post(url, body, content_type="application/json")

    return _


@pytest.fixture
def make_office_body() -> Callable[..., dict]:
    def _(institution: Institution, **fields) -> dict:
        """An office as sent to the API, unbounded and on all timelines."""
        return {"institutionId": institution.id, **fields}

    return _


@pytest.fixture
def read_offices() -> Callable[[HttpResponse], list[dict]]:
    def _(response: HttpResponse) -> list[dict]:
        """The offices of the only person in a response."""
        [holder] = response.json()
        return holder["offices"]

    return _


@pytest.fixture
def saved_office_ids() -> Callable[[Person], list[int]]:
    def _(person: Person) -> list[int]:
        return list(person.office_spans.values_list("id", flat=True))

    return _


@pytest.fixture
def count_queries() -> Callable[..., int]:
    def _(client, url: str) -> int:
        with CaptureQueriesContext(connection) as queries:
            client.get(url)
        return len(queries)

    return _
