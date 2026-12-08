from rest_framework.fields import empty

from common.models import PartyMembership, PartyMembershipPeriod, Person
from ._base import LCCModelSerializer
from ._party_time_frame import (
    PartyTimeFrameInputSerializer,
    PartyTimeFrameSerializer,
    PeopleFromTimeFrameRowsSerializer,
    PersonNameSerializer,
)
from ._person import AllowedPersonField


class PartyMembershipPeriodSerializer(PartyTimeFrameSerializer):
    """A membership period, repeated for each timeline it applies to."""

    class Meta(PartyTimeFrameSerializer.Meta):
        model = PartyMembershipPeriod


class _ActiveMembershipRowsSerializer(PeopleFromTimeFrameRowsSerializer):
    time_frames_field = "active_memberships"


class PartyMembershipListSerializer(PersonNameSerializer):
    """A person's active party memberships.

    With ``many=True``, the serializer works on membership period rows
    containing a person's ``person_id`` and ``person_name``. The rows of a
    person are grouped together into one entry, see
    :class:`PeopleFromTimeFrameRowsSerializer`.
    """

    active_memberships = PartyMembershipPeriodSerializer(many=True, read_only=True)

    class Meta(PersonNameSerializer.Meta):
        fields = [*PersonNameSerializer.Meta.fields, "active_memberships"]
        list_serializer_class = _ActiveMembershipRowsSerializer


class PartyMembershipDetailSerializer(PersonNameSerializer):
    """A person's party membership history.

    The serializer takes the person as a dict, with the membership periods in
    ``time_frames``.
    """

    member_of = PartyMembershipPeriodSerializer(
        source="time_frames", many=True, read_only=True
    )

    class Meta(PersonNameSerializer.Meta):
        fields = [*PersonNameSerializer.Meta.fields, "member_of"]


class PartyMembershipPeriodInputSerializer(PartyTimeFrameInputSerializer):
    """A membership period to add to a person."""

    class Meta(PartyTimeFrameInputSerializer.Meta):
        model = PartyMembershipPeriod


# a missing or null person ID is a client error (400), not an unknown person (404)
class _RequiredPersonField(AllowedPersonField):
    def validate_empty_values(self, data):
        if data is empty:
            self.fail("required")
        if data is None:
            self.fail("null")
        return super().validate_empty_values(data)


class PartyMembershipCreateSerializer(LCCModelSerializer):
    """Serialize membership periods to be added to a person's party membership history.

    The request body names the person as ``personId`` and the membership
    periods to add as ``memberOf``. The person is checked first: see
    :class:`AllowedPersonField`.
    """

    person_id = _RequiredPersonField(source="person")
    member_of = PartyMembershipPeriodInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = Person
        fields = ["person_id", "member_of"]

    def create(self, validated_data):
        """Add the membership periods to the person's membership record.

        The membership record is created along with the person's first
        membership period.

        :param validated_data: The validated ``person`` and ``member_of``.
        :returns: The person the membership periods were added to.
        :raises django.core.exceptions.ValidationError: If a membership period
            conflicts with the time frames already recorded. Membership periods
            saved before it are not rolled back unless the caller runs in a
            transaction.
        """
        person = validated_data["person"]
        membership, _ = PartyMembership.objects.get_or_create(person=person)
        for attrs in validated_data["member_of"]:
            PartyMembershipPeriod.objects.occupy(membership, **attrs)
        return person
