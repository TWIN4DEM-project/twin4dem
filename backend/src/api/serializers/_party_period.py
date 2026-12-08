from abc import ABCMeta, abstractmethod
from itertools import groupby
from operator import itemgetter

from rest_framework import serializers

from common.models import Person
from ._base import LCCModelSerializer


class PartyTimeFrameSerializer(LCCModelSerializer):
    """A time frame linked to a party on a timeline.

    It serializes any model with time frames linked to a party, which its
    subclasses name in ``Meta.model``. When no timeline is specified, the
    timeline is ``"*"``.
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


class PersonNameSerializer(LCCModelSerializer):
    """A person, to which subclasses add the person's periods with a party."""

    class Meta:
        model = Person
        fields = ["id", "name"]
        read_only_fields = ["name"]


class PeopleFromPeriodRowsSerializer(serializers.ListSerializer, metaclass=ABCMeta):
    """Group period rows by their ``person_id`` and ``person_name``.

    Every subclass sets ``periods_field``.

    .. note::
       The rows must be sorted by person, because only consecutive rows of a
       person are grouped together.
    """

    @property
    @abstractmethod
    def periods_field(self) -> str:
        """The field that holds the periods of a person."""

    def to_representation(self, data):
        by_person = itemgetter("person_id", "person_name")
        people = [
            {
                "id": person_id,
                "name": person_name,
                self.periods_field: list(periods),
            }
            for (person_id, person_name), periods in groupby(data, key=by_person)
        ]
        return super().to_representation(people)
