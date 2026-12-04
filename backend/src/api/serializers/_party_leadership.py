from rest_framework import serializers

from common.models import PartyLeadershipStint, Person

from ._base import LCCModelSerializer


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
