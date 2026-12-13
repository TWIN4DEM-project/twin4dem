from django.core.exceptions import ValidationError

from common.models import (
    PartyLeadership,
    PartyLeadershipStint,
    PartyMembership,
    Person,
)

from ._base import LCCModelSerializer
from ._party_time_frame import (
    PartyTimeFrameInputSerializer,
    PartyTimeFrameSerializer,
    PeopleFromTimeFrameRowsSerializer,
    PersonNameSerializer,
)
from ._person import AllowedPersonField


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


class PartyLeadershipStintInputSerializer(PartyTimeFrameInputSerializer):
    """A leadership stint to add to a person."""

    class Meta(PartyTimeFrameInputSerializer.Meta):
        model = PartyLeadershipStint

    @staticmethod
    def validate_membership(person, attrs):
        """Ensure the person is a valid member of the party
        throughout the leadership stint.
        """
        if not PartyMembership.objects.covers_leadership_stint(
            person=person,
            party=attrs["party"],
            timelines=attrs.get("timelines") or [],
            valid_from=attrs.get("valid_from"),
            valid_to=attrs.get("valid_to"),
        ):
            raise ValidationError(
                "The person must be a valid member of the party "
                "on all applicable timelines throughout the "
                "entire leadership stint."
            )


class PartyLeadershipCreateSerializer(LCCModelSerializer):
    """Serialize multiple leadership stints to be added to a person's career.

    The request body names the person as ``personId`` and the stints to add
    as ``stints``. The person is checked first: see :class:`AllowedPersonField`.
    """

    person_id = AllowedPersonField(source="person")
    stints = PartyLeadershipStintInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = Person
        fields = ["person_id", "stints"]

    def create(self, validated_data):
        """Record the stints for the person in a single leadership record.

        The leadership record is created along with the first stint of the
        person.

        :param validated_data: The validated ``person`` and ``stints``.
        :returns: The person the stints were added to.
        :raises django.core.exceptions.ValidationError: If the person is not
            a valid party member throughout a leadership stint, or if a stint
            conflicts with the time frames already recorded; stints saved
            before a conflict are not rolled back unless the caller runs
            in a transaction.
        """
        person = validated_data["person"]
        stints = validated_data["stints"]

        for attrs in stints:
            PartyLeadershipStintInputSerializer.validate_membership(person, attrs)

        leadership, _ = PartyLeadership.objects.get_or_create(person=person)

        for attrs in stints:
            PartyLeadershipStint.objects.occupy(leadership, **attrs)

        return person
