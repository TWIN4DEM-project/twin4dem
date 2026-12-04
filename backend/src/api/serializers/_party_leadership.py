from itertools import groupby
from operator import itemgetter

from rest_framework import serializers

from common.models import PartyLeadership, PartyLeadershipStint, Person
from ._base import LCCModelSerializer
from ._institution import AllowedTimelineField
from ._party_position import AllowedPartyField
from ._timeline import (
    validate_current_settings_timeline,
    validate_time_frame_interval,
)


class PartyLeadershipStintSerializer(LCCModelSerializer):
    """A leadership stint, repeated for each timeline it applies to."""

    party = serializers.CharField(source="party_name", read_only=True)
    timeline_id = serializers.IntegerField(allow_null=True, read_only=True)
    timeline = serializers.SerializerMethodField()

    class Meta:
        model = PartyLeadershipStint
        fields = [
            "id",
            "party_id",
            "party",
            "timeline_id",
            "timeline",
            "valid_from",
            "valid_to",
        ]

    def get_timeline(self, stint: dict) -> str:
        return stint["timeline"] if stint["timeline"] is not None else "*"


class _PeopleFromStintRowsSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        by_person = itemgetter("person_id", "person_name")
        people = [
            {
                "id": person_id,
                "name": person_name,
                "current_leader_of": stints,
            }
            for (person_id, person_name), group in groupby(data, key=by_person)
            if len(stints := list(group)) > 0
        ]
        return super().to_representation(people)


class _BasePartyLeadershipSerializer(LCCModelSerializer):
    class Meta:
        model = Person
        fields = ["id", "name"]
        read_only_fields = ["name"]


class PartyLeadershipListSerializer(_BasePartyLeadershipSerializer):
    """A person's current party leadership stints.

    With ``many=True``, the serializer works on leadership stint rows containing
    a person's ``person_id`` and ``person_name``. The rows of a person are
    grouped together into one entry.

    .. note::
       The rows must be sorted by person, because only consecutive rows of a
       person are grouped together.
    """

    current_leader_of = PartyLeadershipStintSerializer(many=True, read_only=True)

    class Meta(_BasePartyLeadershipSerializer.Meta):
        fields = [*_BasePartyLeadershipSerializer.Meta.fields, "current_leader_of"]
        list_serializer_class = _PeopleFromStintRowsSerializer


class PartyLeadershipDetailSerializer(_BasePartyLeadershipSerializer):
    """A person's party leadership career (past and present leadership stints).

    The serializer takes the person as a dict. A person without leadership
    stints presents no interest.
    """

    leader_of = PartyLeadershipStintSerializer(many=True, read_only=True)

    class Meta(_BasePartyLeadershipSerializer.Meta):
        fields = [*_BasePartyLeadershipSerializer.Meta.fields, "leader_of"]


class PartyLeadershipStintInputSerializer(LCCModelSerializer):
    """A leadership stint to add to a person.

    When ``timelineIds`` is left out or ``null`` then the leadership stint is
    applicable on all timelines. The validated data are the keyword arguments
    of the time frame query set's ``occupy``, which validates and saves the
    input data.
    """

    party_id = AllowedPartyField(source="party")
    timeline_ids = serializers.ListField(
        child=AllowedTimelineField(),
        allow_null=True,
        required=False,
        source="timelines",
    )

    class Meta:
        model = PartyLeadershipStint
        fields = ["party_id", "timeline_ids", "valid_from", "valid_to"]

    def validate(self, attrs):
        attrs["timelines"] = attrs.get("timelines") or []
        validate_time_frame_interval(attrs.get("valid_from"), attrs.get("valid_to"))
        validate_current_settings_timeline(self.context["request"], attrs["timelines"])
        return attrs


class PartyLeadershipCreateSerializer(PartyLeadershipDetailSerializer):
    """Serialize multiple leadership stints to be added to a person's career.

    The request body is a bare list of stints, while the response is the
    person as shown by :class:`PartyLeadershipDetailSerializer`. The list is
    therefore validated as the write-only ``stints`` field. The person is not
    part of the body: it must be passed to ``save`` as ``person``.

    .. note::
       ``create`` returns the person as it was passed to ``save``, while the
       response is built from the person's career dict. Serialize that dict
       rather than reading ``data`` after ``save``.
    """

    stints = PartyLeadershipStintInputSerializer(
        many=True, allow_empty=False, write_only=True
    )

    class Meta(PartyLeadershipDetailSerializer.Meta):
        fields = [*PartyLeadershipDetailSerializer.Meta.fields, "stints"]

    def to_internal_value(self, data):
        return super().to_internal_value({"stints": data})

    def create(self, validated_data):
        """Record the stints for the person in a single leadership record.

        The leadership record is created along with the first stint of the
        person.

        :param validated_data: The validated ``stints`` and the ``person``
            passed to ``save``.
        :returns: The person the stints were added to.
        :raises django.core.exceptions.ValidationError: If a stint conflicts
            with the time frames already recorded; stints saved before it are
            not rolled back unless the caller runs in a transaction.
        """
        person = validated_data["person"]
        leadership, _ = PartyLeadership.objects.get_or_create(person=person)
        for attrs in validated_data["stints"]:
            PartyLeadershipStint.objects.occupy(leadership, **attrs)
        return person
