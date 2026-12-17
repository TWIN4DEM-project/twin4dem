
import pytest
from django.core.exceptions import ValidationError

from common.models import PartyLeadership, PartyMembership, Person

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_membership():
    def _(person, party, timelines=(), valid_from=None, valid_to=None):
        membership, _ = PartyMembership.objects.get_or_create(person=person)

        return membership.periods.occupy(
            membership,
            valid_from=valid_from,
            valid_to=valid_to,
            timelines=timelines,
            party=party,
        )

    return _


def test_party_leadership_stores_party_on_stint(
    party_leader, majority_party, make_membership
):
    make_membership(party_leader.person, majority_party)

    stint = party_leader.stints.occupy(party_leader, party=majority_party)

    assert party_leader.stints.count() == 1
    assert list(party_leader.time_frames.all()) == [stint]
    assert stint.subject == party_leader
    assert stint.party == majority_party
    assert party_leader.person.leadership_stints.get() == stint
    assert majority_party.leader_stints.get() == stint


def test_person_sees_only_own_leadership_stints(
    test_person,
    test_country,
    majority_party,
    opposition_party,
    default_timeline,
    alternate_timeline,
    party_leader,
    make_membership,
):
    other = Person.objects.create(name="other", country=test_country)
    other_leader = PartyLeadership.objects.create(person=other)

    make_membership(other, opposition_party, timelines=[default_timeline])
    make_membership(test_person, majority_party, timelines=[default_timeline])
    make_membership(test_person, opposition_party, timelines=[alternate_timeline])

    other_leader.stints.occupy(
        other_leader, timelines=[default_timeline], party=opposition_party
    )
    party_leader.stints.occupy(
        party_leader, timelines=[default_timeline], party=majority_party
    )
    party_leader.stints.occupy(
        party_leader, timelines=[alternate_timeline], party=opposition_party
    )

    stints = list(test_person.leadership_stints.all())

    assert len(stints) == 2
    assert {stint.party for stint in stints} == {majority_party, opposition_party}
    assert all(stint.subject.person == test_person for stint in stints)


def test_person_cannot_lead_two_parties_simultaneously(
    party_leader,
    majority_party,
    opposition_party,
    default_timeline,
    dt,
    make_membership,
):
    make_membership(
        party_leader.person,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2010),
        timelines=[default_timeline],
    )

    party_leader.stints.occupy(
        party_leader,
        valid_from=dt(2000),
        valid_to=dt(2010),
        timelines=[default_timeline],
        party=majority_party,
    )

    with pytest.raises(ValidationError) as err_proxy:
        party_leader.stints.occupy(
            party_leader,
            valid_from=dt(2009),
            valid_to=dt(2011),
            timelines=[default_timeline],
            party=opposition_party,
        )

    assert err_proxy.value.message_dict == {
        "__all__": [
            "'a test name' leader already occupies the time frame "
            "[2000-01-01 00:00:00+00:00, 2010-01-01 00:00:00+00:00) "
            "on timeline 'default'."
        ]
    }


def test_person_can_switch_parties_sequentially(
    party_leader,
    test_person,
    majority_party,
    opposition_party,
    default_timeline,
    dt,
    make_membership,
):
    make_membership(
        test_person,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2010),
        timelines=[default_timeline],
    )
    make_membership(
        test_person,
        opposition_party,
        valid_from=dt(2010),
        valid_to=dt(2020),
        timelines=[default_timeline],
    )

    first = party_leader.stints.occupy(
        party_leader,
        valid_from=dt(2000),
        valid_to=dt(2010),
        timelines=[default_timeline],
        party=majority_party,
    )
    second = party_leader.stints.occupy(
        party_leader,
        valid_from=dt(2010),
        valid_to=dt(2020),
        timelines=[default_timeline],
        party=opposition_party,
    )

    assert first.valid_to == second.valid_from
    assert first.party == majority_party
    assert second.party == opposition_party


def test_person_can_switch_parties_sequentially_on_all_timelines(
    party_leader, majority_party, opposition_party, dt, make_membership
):
    make_membership(
        party_leader.person,
        majority_party,
        valid_from=dt(2000),
        valid_to=dt(2010),
    )
    make_membership(
        party_leader.person,
        opposition_party,
        valid_from=dt(2010),
        valid_to=dt(2020),
    )

    first = party_leader.stints.occupy(
        party_leader, valid_from=dt(2000), valid_to=dt(2010), party=majority_party
    )
    second = party_leader.stints.occupy(
        party_leader, valid_from=dt(2010), valid_to=dt(2020), party=opposition_party
    )

    assert list(party_leader.stints.order_by("valid_from")) == [first, second]


def test_person_can_lead_two_parties_on_different_timelines(
    party_leader,
    majority_party,
    opposition_party,
    default_timeline,
    alternate_timeline,
    make_membership,
):
    make_membership(
        party_leader.person,
        majority_party,
        timelines=[default_timeline],
    )
    make_membership(
        party_leader.person,
        opposition_party,
        timelines=[alternate_timeline],
    )

    default_stint = party_leader.stints.occupy(
        party_leader, timelines=[default_timeline], party=majority_party
    )
    alternate_stint = party_leader.stints.occupy(
        party_leader, timelines=[alternate_timeline], party=opposition_party
    )

    assert set(party_leader.stints.all()) == {default_stint, alternate_stint}


def test_two_people_can_lead_simultaneously(
    test_country,
    party_leader,
    majority_party,
    opposition_party,
    default_timeline,
    make_membership,
):
    other = Person.objects.create(name="other", country=test_country)
    other_leader = PartyLeadership.objects.create(person=other)

    make_membership(
        party_leader.person,
        majority_party,
        timelines=[default_timeline],
    )
    make_membership(
        other,
        opposition_party,
        timelines=[default_timeline],
    )

    party_leader.stints.occupy(
        party_leader, timelines=[default_timeline], party=majority_party
    )
    other_leader.stints.occupy(
        other_leader, timelines=[default_timeline], party=opposition_party
    )

    assert party_leader.stints.count() == 1
    assert other_leader.stints.count() == 1


def test_two_people_can_lead_the_same_party_simultaneously(
    test_country,
    party_leader,
    majority_party,
    default_timeline,
    make_membership,
):
    other = Person.objects.create(name="other", country=test_country)
    other_leader = PartyLeadership.objects.create(person=other)

    make_membership(
        party_leader.person,
        majority_party,
        timelines=[default_timeline],
    )
    make_membership(
        other,
        majority_party,
        timelines=[default_timeline],
    )

    party_leader.stints.occupy(
        party_leader, timelines=[default_timeline], party=majority_party
    )
    other_leader.stints.occupy(
        other_leader, timelines=[default_timeline], party=majority_party
    )

    assert party_leader.stints.count() == 1
    assert other_leader.stints.count() == 1


def test_party_leadership_stint_requires_a_party(party_leader):
    with pytest.raises(ValidationError) as err_proxy:
        party_leader.stints.occupy(party_leader)

    assert err_proxy.value.message_dict == {"party": ["This field cannot be null."]}


def test_party_leadership_stint_requires_membership(party_leader, majority_party):
    with pytest.raises(ValidationError) as err_proxy:
        party_leader.stints.occupy(
            party_leader,
            party=majority_party,
        )

    assert err_proxy.value.message_dict == {
        "__all__": [
            "The person must be a valid member of the party "
            "on all applicable timelines throughout the "
            "entire leadership stint."
        ]
    }

    assert not party_leader.stints.exists()
