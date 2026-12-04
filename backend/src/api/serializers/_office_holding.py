from rest_framework import serializers

from common.models import OfficeSpan, Person

from ._base import LCCModelSerializer


class OfficeSpanSerializer(LCCModelSerializer):
    """An office span, where the timeline "*" means all timelines."""

    timeline = serializers.SerializerMethodField()

    class Meta:
        model = OfficeSpan
        fields = ["id", "timeline", "role", "is_head", "institution_id"]

    def get_timeline(self, span: dict) -> str:
        return span["timeline"] if span["timeline"] is not None else "*"


class OfficeHoldingListSerializer(LCCModelSerializer):
    """A person with the offices they hold right now."""

    current_office = OfficeSpanSerializer(many=True, read_only=True, source="offices")

    class Meta:
        model = Person
        fields = ["id", "name", "current_office"]


class OfficeHoldingSerializer(LCCModelSerializer):
    """A person with all of their offices."""

    offices = OfficeSpanSerializer(many=True, read_only=True)

    class Meta:
        model = Person
        fields = ["id", "name", "offices"]
