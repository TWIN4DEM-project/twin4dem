import pytest
from django.db import IntegrityError, transaction
from django.db.models import OneToOneRel

from common.models import (
    OfficeHolding,
    PartyLeadership,
    PartyMembership,
    Person,
)

pytestmark = pytest.mark.django_db

RELATIONS = [
    pytest.param(OfficeHolding, "institutional_career", id="office-holding"),
    pytest.param(PartyLeadership, "party_leadership", id="party-leadership"),
    pytest.param(PartyMembership, "party_membership", id="party-membership"),
]


@pytest.mark.parametrize(("model", "related_name"), RELATIONS)
def test_person_registers_reverse_relation_when_model_declares_related_name(
    model, related_name
):
    relation = Person._meta.get_field(related_name)

    assert isinstance(relation, OneToOneRel)
    assert relation.related_model is model


@pytest.mark.parametrize(("model", "related_name"), RELATIONS)
def test_person_reverse_accessor_returns_related_record(
    test_person, model, related_name
):
    record = model.objects.create(person=test_person)

    assert getattr(test_person, related_name) == record


@pytest.mark.parametrize(("model", "_related_name"), RELATIONS)
def test_second_record_for_same_person_raises_integrity_error(
    test_person, model, _related_name
):
    model.objects.create(person=test_person)

    with pytest.raises(IntegrityError), transaction.atomic():
        model.objects.create(person=test_person)
