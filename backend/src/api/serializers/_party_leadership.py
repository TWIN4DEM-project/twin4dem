from rest_framework import serializers

from common.models import PartyLeadershipStint, Person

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


class PartyLeadershipListSerializer(LCCModelSerializer):
    """A person with the party leadership stints they hold right now."""

    current_leader_of = PartyLeadershipStintSerializer(many=True, read_only=True)

    class Meta:
        model = Person
        fields = ["id", "name", "current_leader_of"]


class PartyLeadershipDetailSerializer(PartyLeadershipListSerializer):
    """A person with every party leadership stint they hold or have held."""

    leader_of = PartyLeadershipStintSerializer(many=True, read_only=True)

    class Meta(PartyLeadershipListSerializer.Meta):
        fields = ["id", "name", "leader_of"]


class PartyLeadershipStintCreateSerializer(LCCModelSerializer):
    """A leadership stint to add to a person.

    ``timelineIds`` left out or ``null`` applies the stint to all timelines.
    The validated data are the keyword arguments of the time frame query set's
    ``occupy``, which validates and saves the stint.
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
