from common.models import PartyMembershipPeriod
from ._party_period import (
    PartyPeriodSerializer,
    PeopleFromPeriodRowsSerializer,
    PersonPartyPeriodsSerializer,
)


class PartyMembershipPeriodSerializer(PartyPeriodSerializer):
    """A membership period, repeated for each timeline it applies to."""

    class Meta(PartyPeriodSerializer.Meta):
        model = PartyMembershipPeriod


class PartyMembershipListSerializer(PersonPartyPeriodsSerializer):
    """A person's active party memberships.

    With ``many=True``, the serializer works on membership period rows
    containing a person's ``person_id`` and ``person_name``. The rows of a
    person are grouped together into one entry, see
    :class:`PeopleFromPeriodRowsSerializer`.
    """

    periods_field = "active_memberships"
    active_memberships = PartyMembershipPeriodSerializer(many=True, read_only=True)

    class Meta(PersonPartyPeriodsSerializer.Meta):
        fields = [*PersonPartyPeriodsSerializer.Meta.fields, "active_memberships"]
        list_serializer_class = PeopleFromPeriodRowsSerializer
