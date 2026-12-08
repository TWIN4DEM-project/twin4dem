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
from ._person import PersonListSerializer, PersonSerializer


class PersonDetailSerializer(PersonListSerializer):
    leader_of = serializers.SerializerMethodField()
    offices = serializers.SerializerMethodField()

    class Meta(PersonListSerializer.Meta):
        fields = [
            *PersonListSerializer.Meta.fields,
            "leader_of",
            "offices",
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


class NestedOfficeInputSerializer(_OfficeInputSerializer):
    def get_fields(self):
        fields = super().get_fields()
        fields["timeline_ids"].required = True
        return fields


class NestedLeadershipInputSerializer(
    PartyLeadershipStintInputSerializer
):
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

    class Meta(PersonSerializer.Meta):
        fields = [
            *PersonSerializer.Meta.fields,
            "leader_of",
            "offices",
        ]

    def to_internal_value(self, data):
        if "memberOf" in data or "member_of" in data:
            raise serializers.ValidationError(
                {"memberOf": "Party membership is not supported yet."}
            )

        return super().to_internal_value(data)

    @transaction.atomic
    def create(self, validated_data):
        leadership_stints = validated_data.pop("leader_of", [])
        offices = validated_data.pop("offices", [])

        person = super().create(validated_data)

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

        return person

    def _create_satellites(
            self,
            person,
            items,
            field_name,
            input_name,
            serializer_class,
    ):
        satellite_serializer = serializer_class(
            context=self.context
        )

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
            raise serializers.ValidationError(
                {field_name: errors}
            )