import pytest
from django.db import transaction

from common.models import PartyMembership


@pytest.fixture
def make_membership_period_body():
    def _(party, **fields) -> dict:
        return {"partyId": party.id, **fields}

    return _


@pytest.fixture
def make_party_member():
    def _(person, party, timelines=(), valid_from=None, valid_to=None):
        with transaction.atomic():
            membership, _ = PartyMembership.objects.get_or_create(person=person)
            return membership.periods.occupy(
                membership, valid_from, valid_to, timelines, party=party
            )

    return _
