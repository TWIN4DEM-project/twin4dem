
import pytest
from django.db import transaction

from common.models import PartyLeadership, PartyMembership


@pytest.fixture
def make_stint_body():
    def _(party, **fields) -> dict:
        """A leadership stint as sent to the API, unbounded and on all timelines."""
        return {"partyId": party.id, **fields}

    return _


@pytest.fixture
def make_party_leader(make_party_member):
    def _(person, party, timelines=(), valid_from=None, valid_to=None):
        timelines = list(timelines)

        with transaction.atomic():
            if not person.membership_periods.filter(party=party).covers(
                valid_from,
                valid_to,
                timelines,
            ):
                make_party_member(
                    person,
                    party,
                    timelines=timelines,
                    valid_from=valid_from,
                    valid_to=valid_to,
                )

            leadership, _ = PartyLeadership.objects.get_or_create(person=person)

            return leadership.stints.occupy(
                leadership, valid_from, valid_to, timelines, party=party
            )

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
