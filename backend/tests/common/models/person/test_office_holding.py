import pytest
from common.models import OfficeHolding, OfficeSpan


pytestmark = pytest.mark.django_db


def test_senator(test_person, senat):
    career = OfficeHolding.objects.create(person=test_person)
    career.spans.occupy(career, institution=senat)

    assert career is not None
    assert career.person == test_person
    assert test_person.institutional_career == career
    assert senat.office_holders.count() == 1
    assert senat.office_holders.get().subject == career

    assert test_person.office_spans.count() == 1
    actual = test_person.office_spans.get()
    assert actual.institution == senat
    assert actual.role is None
    assert not actual.is_head


def test_prime_minister(test_person, cabinet):
    minister = OfficeHolding.objects.create(person=test_person)
    minister.spans.occupy(minister, institution=cabinet, is_head=True)

    assert test_person.office_spans.count() == 1
    actual: OfficeSpan = test_person.office_spans.get()
    assert actual.is_head
    assert actual.role is None


def test_minister_custom_role(test_person, cabinet):
    minister = OfficeHolding.objects.create(person=test_person)
    minister.spans.occupy(minister, institution=cabinet, role="minister of culture")

    assert test_person.office_spans.count() == 1
    actual: OfficeSpan = test_person.office_spans.get()
    assert actual.role == "minister of culture"
    assert not actual.is_head


def test_senator_office_span(test_person, senat, dt, django_assert_max_num_queries):
    career = OfficeHolding.objects.create(person=test_person)
    span = career.spans.occupy(
        career, institution=senat, valid_from=dt(2022), valid_to=dt(2025)
    )

    with django_assert_max_num_queries(1):
        person_spans = list(test_person.office_spans.all())

    assert len(person_spans) == 1
    assert person_spans[0] == span


def test_person_can_hold_offices_sequentially(test_person, cabinet, senat, dt):
    career = OfficeHolding.objects.create(person=test_person)
    minister = career.spans.occupy(
        career, valid_from=dt(2000), valid_to=dt(2010), institution=cabinet
    )
    senator = career.spans.occupy(
        career, valid_from=dt(2010), valid_to=dt(2020), institution=senat
    )

    assert list(career.spans.order_by("valid_from")) == [minister, senator]


def test_person_can_hold_two_offices_simultaneously(test_person, cabinet, senat, dt):
    career = OfficeHolding.objects.create(person=test_person)
    minister = career.spans.occupy(
        career, valid_from=dt(2000), valid_to=dt(2010), institution=cabinet
    )
    senator = career.spans.occupy(
        career, valid_from=dt(2005), valid_to=dt(2015), institution=senat
    )

    assert list(career.spans.order_by("valid_from")) == [minister, senator]
