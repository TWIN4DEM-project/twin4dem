from rest_framework import serializers

from common.models import PartyLeadership, PartyLeadershipStint
from ._base import LCCModelSerializer
from ._institution import AllowedTimelineField
from ._party_time_frame import (
    PartyTimeFrameSerializer,
    PeopleFromTimeFrameRowsSerializer,
    PersonNameSerializer,
)
from ._party_position import AllowedPartyField
from ._person import AllowedPersonField
from ._timeline import (
    validate_current_settings_timeline,
    validate_time_frame_interval,
)


class PartyLeadershipStintSerializer(PartyTimeFrameSerializer):
    """A leadership stint, repeated for each timeline it applies to."""

    class Meta(PartyTimeFrameSerializer.Meta):
        model = PartyLeadershipStint


class _CurrentLeadershipRowsSerializer(PeopleFromTimeFrameRowsSerializer):
    time_frames_field = "current_leader_of"


class PartyLeadershipListSerializer(PersonNameSerializer):
    """A person's current party leadership stints.

    With ``many=True``, the serializer works on leadership stint rows containing
    a person's ``person_id`` and ``person_name``. The rows of a person are
    grouped together into one entry, see :class:`PeopleFromTimeFrameRowsSerializer`.
    """

    current_leader_of = PartyLeadershipStintSerializer(many=True, read_only=True)

    class Meta(PersonNameSerializer.Meta):
        fields = [*PersonNameSerializer.Meta.fields, "current_leader_of"]
        list_serializer_class = _CurrentLeadershipRowsSerializer


class PartyLeadershipDetailSerializer(PersonNameSerializer):
    """A person's party leadership career (past and present leadership stints).

    The serializer takes the person as a dict, with the stints in ``time_frames``.
    A person without leadership stints presents no interest.
    """

    leader_of = PartyLeadershipStintSerializer(
        source="time_frames", many=True, read_only=True
    )

    class Meta(PersonNameSerializer.Meta):
        fields = [*PersonNameSerializer.Meta.fields, "leader_of"]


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

    The request body names the person as ``personId`` and the stints to add
    as ``stints``, while the response is the person as shown by
    :class:`PartyLeadershipDetailSerializer`. The input fields are therefore
    write-only. The person is checked first: see :class:`AllowedPersonField`.

    .. note::
       ``create`` returns the person, while the response is built from the
       person's career dict. Serialize that dict rather than reading ``data``
       after ``save``.
    """

    person_id = AllowedPersonField(source="person", write_only=True)
    stints = PartyLeadershipStintInputSerializer(
        many=True, allow_empty=False, write_only=True
    )

    class Meta(PartyLeadershipDetailSerializer.Meta):
        fields = ["person_id", *PartyLeadershipDetailSerializer.Meta.fields, "stints"]

    def create(self, validated_data):
        """Record the stints for the person in a single leadership record.

        The leadership record is created along with the first stint of the
        person.

        :param validated_data: The validated ``person`` and ``stints``.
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
