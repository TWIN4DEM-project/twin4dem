import pytest
from django.db import transaction

from common.models import PartyMembership


@pytest.fixture
def make_party_member():
    def _(person, party, timelines=(), valid_from=None, valid_to=None):
        with transaction.atomic():
            membership = PartyMembership.objects.create(person=person)
            return membership.periods.occupy(
                membership, valid_from, valid_to, timelines, party=party
            )

    return _
