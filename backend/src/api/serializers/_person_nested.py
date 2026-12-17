from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F
from rest_framework import serializers

from ._office_holding import (
    OfficeHoldingCreateSerializer,
    OfficeSpanSerializer,
    _OfficeInputSerializer,
)
from ._party_leadership import (
    PartyLeadershipCreateSerializer,
    PartyLeadershipStintInputSerializer,
    PartyLeadershipStintSerializer,
)
from ._party_membership import (
    PartyMembershipCreateSerializer,
    PartyMembershipPeriodInputSerializer,
    PartyMembershipPeriodSerializer,
)
from ._person import PersonListSerializer, PersonSerializer


class PersonDetailSerializer(PersonListSerializer):
    leader_of = serializers.SerializerMethodField()
    offices = serializers.SerializerMethodField()
    member_of = serializers.SerializerMethodField()

    class Meta(PersonListSerializer.Meta):
        fields = [
            *PersonListSerializer.Meta.fields,
            "leader_of",
            "offices",
            "member_of",
        ]

    def get_leader_of(self, person):
        stints = person.leadership_stints.order_by(
            F("valid_from").asc(nulls_first=True),
            "id",
            "timelines__id",
        ).values(
            "id",
            "valid_from",
            "valid_to",
            "party_id",
            party_name=F("party__label"),
            timeline_id=F("timelines__id"),
            timeline=F("timelines__label"),
        )

        return PartyLeadershipStintSerializer(
            stints,
            many=True,
            context=self.context,
        ).data

    def get_offices(self, person):
        spans = person.office_spans.order_by(
            F("valid_from").asc(nulls_first=True),
            "id",
            "timelines__id",
        ).values(
            "id",
            "role",
            "is_head",
            "institution_id",
            timeline=F("timelines__label"),
        )

        return OfficeSpanSerializer(
            spans,
            many=True,
            context=self.context,
        ).data

    def get_member_of(self, person):
        periods = person.membership_periods.order_by(
            F("valid_from").asc(nulls_first=True),
            "id",
            "timelines__id",
        ).values(
            "id",
            "valid_from",
            "valid_to",
            "party_id",
            party_name=F("party__label"),
            timeline_id=F("timelines__id"),
            timeline=F("timelines__label"),
        )

        return PartyMembershipPeriodSerializer(
            periods,
            many=True,
            context=self.context,
        ).data


class NestedOfficeInputSerializer(_OfficeInputSerializer):
    def get_fields(self):
        fields = super().get_fields()
        fields["timeline_ids"].required = True
        return fields


class NestedLeadershipInputSerializer(PartyLeadershipStintInputSerializer):
    def get_fields(self):
        fields = super().get_fields()
        fields["timeline_ids"].required = True
        return fields


class NestedMembershipInputSerializer(PartyMembershipPeriodInputSerializer):
    def get_fields(self):
        fields = super().get_fields()
        fields["timeline_ids"].required = True
        return fields


class PersonCreateSerializer(PersonSerializer):
    leader_of = NestedLeadershipInputSerializer(
        many=True,
        required=False,
        write_only=True,
    )

    offices = NestedOfficeInputSerializer(
        many=True,
        required=False,
        write_only=True,
    )

    member_of = NestedMembershipInputSerializer(
        many=True,
        required=False,
        write_only=True,
    )

    class Meta(PersonSerializer.Meta):
        fields = [*PersonSerializer.Meta.fields, "leader_of", "offices", "member_of"]

    @transaction.atomic
    def create(self, validated_data):
        leadership_stints = validated_data.pop("leader_of", [])
        offices = validated_data.pop("offices", [])
        membership_periods = validated_data.pop("member_of", [])

        person = super().create(validated_data)

        self._create_satellites(
            person,
            membership_periods,
            "member_of",
            "member_of",
            PartyMembershipCreateSerializer,
        )

        self._create_satellites(
            person,
            leadership_stints,
            "leader_of",
            "stints",
            PartyLeadershipCreateSerializer,
        )

        self._create_satellites(
            person,
            offices,
            "offices",
            "offices",
            OfficeHoldingCreateSerializer,
        )

        self._create_satellites(
            person,
            membership_periods,
            "member_of",
            "member_of",
            PartyMembershipCreateSerializer,
        )

        return person

    def _create_satellites(
        self,
        person,
        items,
        field_name,
        input_name,
        serializer_class,
    ):
        satellite_serializer = serializer_class(context=self.context)

        errors = [{} for _ in items]

        for index, item in enumerate(items):
            try:
                with transaction.atomic():
                    satellite_serializer.create(
                        {
                            "person": person,
                            input_name: [item],
                        }
                    )

            except DjangoValidationError as error:
                errors[index] = {
                    "non_field_errors": error.messages,
                }

        if any(errors):
            raise serializers.ValidationError({field_name: errors})
