from collections.abc import Callable

import pytest
from django.http import HttpResponse

from common.models import Institution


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
