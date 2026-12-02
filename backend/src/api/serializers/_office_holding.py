from rest_framework import serializers

from common.models import OfficeSpan, Person

from ._base import LCCModelSerializer


class OfficeSpanSerializer(LCCModelSerializer):
    """An office held by a person, on one timeline or on all of them (null).
    """

    timeline = serializers.SerializerMethodField()

    class Meta:
        model = OfficeSpan
        fields = ["id", "timeline", "role", "is_head", "institution_id"]

    def get_timeline(self, span: OfficeSpan) -> str | None:
        timeline = next(iter(span.timelines.all()), None)
        return timeline.label if timeline is not None else None


class OfficeHoldingListSerializer(LCCModelSerializer):
    """A person with the offices they hold right now.
    """

    current_office = OfficeSpanSerializer(many=True, read_only=True)

    class Meta:
        model = Person
        fields = ["id", "name", "current_office"]
