import pytest

from django.db import transaction
from common.models import Party, PartyLeadership


@pytest.fixture
def make_party_leader():
    def _create_leadership_stint(
        person, party, timelines=(), valid_from=None, valid_to=None
    ):
        with transaction.atomic():
            leadership = PartyLeadership.objects.create(person=person)
            return leadership.stints.occupy(
                leadership, valid_from, valid_to, timelines, party=party
            )

    return _create_leadership_stint


@pytest.fixture
def user_party(user_person):
    return Party.objects.create(country=user_person.country, label="User party")
