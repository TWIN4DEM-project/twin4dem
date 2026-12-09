from abc import ABCMeta, abstractmethod
from itertools import groupby
from operator import itemgetter

from rest_framework import serializers

from common.models import Person
from ._base import LCCModelSerializer
from ._institution import AllowedTimelineField
from ._party_position import AllowedPartyField
from ._timeline import (
    validate_current_settings_timeline,
    validate_time_frame_interval,
)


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

    def get_timeline(self, time_frame: dict) -> str:
        return time_frame["timeline"] if time_frame["timeline"] is not None else "*"


class PartyTimeFrameInputSerializer(LCCModelSerializer):
    """A time frame linked to a party, as sent to the API.

    It reads the time frames of any model linked to a party, which its
    subclasses name in ``Meta.model``. When ``timelineIds`` is left out or
    ``null``, the time frame applies to all timelines. The validated data are
    the keyword arguments of the time frame query set's ``occupy``, which
    validates and saves the input data.
    """

    party_id = AllowedPartyField(source="party")
    timeline_ids = serializers.ListField(
        child=AllowedTimelineField(),
        allow_null=True,
        required=False,
        source="timelines",
    )

    class Meta:
        fields = ["party_id", "timeline_ids", "valid_from", "valid_to"]

    def validate(self, attrs):
        attrs["timelines"] = attrs.get("timelines") or []
        validate_time_frame_interval(attrs.get("valid_from"), attrs.get("valid_to"))
        validate_current_settings_timeline(self.context["request"], attrs["timelines"])
        return attrs


class PersonNameSerializer(LCCModelSerializer):
    """A person, to which subclasses add the person's time frames linked to a party."""

    class Meta:
        model = Person
        fields = ["id", "name"]
        read_only_fields = ["name"]


class PeopleFromTimeFrameRowsSerializer(serializers.ListSerializer, metaclass=ABCMeta):
    """Group time frame rows by their ``person_id`` and ``person_name``.

    Every subclass sets ``time_frames_field``.

    .. note::
       The rows must be sorted by person, because only consecutive rows of a
       person are grouped together.
    """

    @property
    @abstractmethod
    def time_frames_field(self) -> str:
        """The field that holds the time frames of a person."""

    def to_representation(self, data):
        by_person = itemgetter("person_id", "person_name")
        people = [
            {
                "id": person_id,
                "name": person_name,
                self.time_frames_field: list(time_frames),
            }
            for (person_id, person_name), time_frames in groupby(data, key=by_person)
        ]
        return super().to_representation(people)
