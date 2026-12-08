import pytest
from django.db import transaction

from common.models import Party, PartyLeadership


@pytest.fixture
def make_stint_body():
    def _(party, **fields) -> dict:
        """A leadership stint as sent to the API, unbounded and on all timelines."""
        return {"partyId": party.id, **fields}

    return _


@pytest.fixture
def make_party_leader():
    def _(person, party, timelines=(), valid_from=None, valid_to=None):
        with transaction.atomic():
            leadership, _ = PartyLeadership.objects.get_or_create(person=person)
            return leadership.stints.occupy(
                leadership, valid_from, valid_to, timelines, party=party
            )

    return _


@pytest.fixture
def user_party(user_person):
    return Party.objects.create(country=user_person.country, label="User party")
