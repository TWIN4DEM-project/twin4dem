from itertools import groupby
from operator import itemgetter

from rest_framework import serializers

from common.models import Person
from ._base import LCCModelSerializer


class PartyPeriodSerializer(LCCModelSerializer):
    """A period of a person with a party, repeated for each timeline it applies to.

    Subclasses name the period model in ``Meta.model``.
    """

    party = serializers.CharField(source="party_name", read_only=True)
    timeline_id = serializers.IntegerField(allow_null=True, read_only=True)
    timeline = serializers.SerializerMethodField()

    class Meta:
        fields = [
            "id",
            "party_id",
            "party",
            "timeline_id",
            "timeline",
            "valid_from",
            "valid_to",
        ]

    def get_timeline(self, period: dict) -> str:
        return period["timeline"] if period["timeline"] is not None else "*"


class PersonPartyPeriodsSerializer(LCCModelSerializer):
    """A person, to which subclasses add the person's periods with a party."""

    class Meta:
        model = Person
        fields = ["id", "name"]
        read_only_fields = ["name"]


class PeopleFromPeriodRowsSerializer(serializers.ListSerializer):
    """Group period rows by their ``person_id`` and ``person_name``.

    The periods of a person go into the field named by the ``periods_field``
    of the child serializer.

    .. note::
       The rows must be sorted by person, because only consecutive rows of a
       person are grouped together.
    """

    def to_representation(self, data):
        by_person = itemgetter("person_id", "person_name")
        people = [
            {
                "id": person_id,
                "name": person_name,
                self.child.periods_field: list(periods),
            }
            for (person_id, person_name), periods in groupby(data, key=by_person)
        ]
        return super().to_representation(people)
