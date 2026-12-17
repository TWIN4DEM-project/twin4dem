import pytest

from common.models import (
    Institution,
    InstitutionBranch,
    Person,
)
from simulator.db._resolvers import AmbiguousResolutionError, OfficeSpanResolver

pytestmark = pytest.mark.django_db


@pytest.fixture
def cabinet(make_institution) -> Institution:
    return make_institution(InstitutionBranch.EXECUTIVE, "test-cab", size=3)


def test_returns_empty_when_no_spans(world_simulation, cabinet, dt):
    assert OfficeSpanResolver(world_simulation).resolve(cabinet, dt(2022)) == []


def test_returns_overlapping_spans_with_prefetched_person(
    world_simulation,
    cabinet,
    add_office_span,
    default_timeline,
    alternate_timeline,
    dt,
    django_assert_num_queries,
):
    pm = add_office_span(
        cabinet,
        "PM",
        is_head=True,
        valid_from=(2020,),
        valid_to=(2024,),
        timelines=[default_timeline],
    )
    minister = add_office_span(cabinet, "Finance", valid_from=(2020,))
    add_office_span(cabinet, "Former", valid_from=(2018,), valid_to=(2022,))
    add_office_span(cabinet, "Future", valid_from=(2025,))
    add_office_span(
        cabinet, "OtherTL", valid_from=(2020,), timelines=[alternate_timeline]
    )

    spans = OfficeSpanResolver(world_simulation).resolve(cabinet, dt(2022))

    assert {s.person.id: s.is_head for s in spans} == {
        pm.person.id: True,
        minister.person.id: False,
    }
    with django_assert_num_queries(0):
        assert {s.person.name for s in spans} == {"PM", "Finance"}


def test_deduplicates_multiple_spans_for_same_person(
    world_simulation, default_country, make_institution, add_office_span, dt
):
    inst = make_institution(InstitutionBranch.EXECUTIVE, "solo-cab", size=1)
    person = Person.objects.create(name="Multi-Role", country=default_country)
    add_office_span(inst, "Role1", person=person, is_head=False, valid_from=(2020,))
    add_office_span(inst, "Role2", person=person, is_head=True, valid_from=(2021,))

    spans = OfficeSpanResolver(world_simulation).resolve(inst, dt(2022))

    assert len(spans) == 1
    assert spans[0].person.id == person.id
    assert spans[0].is_head is True


def test_return_latest_office_span_even_if_later_span_is_not_head(
    world_simulation, default_country, make_institution, add_office_span, dt
):
    inst = make_institution(InstitutionBranch.EXECUTIVE, "solo-cab", size=1)
    person = Person.objects.create(name="Head-First", country=default_country)
    add_office_span(inst, "HeadRole", person=person, is_head=True, valid_from=(2020,))
    add_office_span(inst, "SideRole", person=person, is_head=False, valid_from=(2021,))

    spans = OfficeSpanResolver(world_simulation).resolve(inst, dt(2022))

    assert len(spans) == 1
    assert spans[0].is_head is False


def test_raises_when_person_count_exceeds_size(
    world_simulation, make_institution, add_office_span, dt
):
    inst = make_institution(InstitutionBranch.EXECUTIVE, "pair-cab", size=2)
    add_office_span(inst, "A", valid_from=(2020,))
    add_office_span(inst, "B", valid_from=(2020,))
    add_office_span(inst, "C", valid_from=(2020,))

    with pytest.raises(AmbiguousResolutionError) as exc_info:
        OfficeSpanResolver(world_simulation).resolve(inst, dt(2022))
    assert isinstance(exc_info.value, ValueError)


def test_raises_when_multiple_heads_exist(
    world_simulation, make_institution, add_office_span, dt
):
    court = make_institution(InstitutionBranch.JUDICIARY, "test-court", size=3)
    add_office_span(court, "Pres1", is_head=True, valid_from=(2020,))
    add_office_span(court, "Pres2", is_head=True, valid_from=(2020,))

    with pytest.raises(AmbiguousResolutionError):
        OfficeSpanResolver(world_simulation).resolve(court, dt(2022))


def test_excludes_non_voting_and_non_full_member_spans(
    world_simulation, cabinet, add_office_span, dt
):
    voting = add_office_span(cabinet, "Minister", valid_from=(2020,))
    add_office_span(cabinet, "Sec1", can_vote=False, valid_from=(2020,))
    add_office_span(cabinet, "Sec2", is_full_member=False, valid_from=(2020,))
    add_office_span(
        cabinet, "Sec3", can_vote=False, is_full_member=False, valid_from=(2020,)
    )

    spans = OfficeSpanResolver(world_simulation).resolve(cabinet, dt(2022))

    assert [s.person.id for s in spans] == [voting.person.id]


def test_excluded_head_does_not_conflict_with_voting_head(
    world_simulation, make_institution, add_office_span, dt
):
    cab = make_institution(InstitutionBranch.EXECUTIVE, "head-cab", size=2)
    voting_head = add_office_span(cab, "PM", is_head=True, valid_from=(2020,))
    add_office_span(
        cab,
        "AltHead",
        is_head=True,
        can_vote=False,
        is_full_member=False,
        valid_from=(2020,),
    )

    spans = OfficeSpanResolver(world_simulation).resolve(cab, dt(2022))

    assert [s.person.id for s in spans] == [voting_head.person.id]
