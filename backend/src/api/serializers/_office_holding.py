from rest_framework import serializers

from common.models import OfficeHolding, OfficeSpan, Person

from ._base import LCCModelSerializer
from ._institution import AllowedInstitutionField, AllowedTimelineField
from ._person import AllowedPersonField
from ._timeline import (
    validate_current_settings_timeline,
    validate_time_frame_interval,
)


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


class _OfficeInputSerializer(LCCModelSerializer):
    institution_id = AllowedInstitutionField(source="institution")
    timeline_ids = serializers.ListField(
        child=AllowedTimelineField(),
        allow_null=True,
        required=False,
        source="timelines",
    )

    class Meta:
        model = OfficeSpan
        fields = [
            "institution_id",
            "role",
            "is_head",
            "timeline_ids",
            "valid_from",
            "valid_to",
        ]

    def validate(self, attrs):
        attrs["timelines"] = attrs.get("timelines") or []
        validate_time_frame_interval(attrs.get("valid_from"), attrs.get("valid_to"))
        validate_current_settings_timeline(self.context["request"], attrs["timelines"])
        return attrs


class OfficeHoldingCreateSerializer(LCCModelSerializer):
    """A person and the offices they hold, where an office without
    ``timelineIds`` is held on all timelines."""

    person_id = AllowedPersonField(source="person")
    offices = _OfficeInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = Person
        fields = ["person_id", "offices"]

    def create(self, validated_data):
        person = validated_data["person"]
        holding, _ = OfficeHolding.objects.get_or_create(person=person)
        for office in validated_data["offices"]:
            OfficeSpan.objects.occupy(holding, **office)
        return person
