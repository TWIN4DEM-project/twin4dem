from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import permissions, routers, serializers, status, viewsets
from rest_framework.response import Response

from api.serializers import (
    PersonCreateSerializer,
    PersonDetailSerializer,
    PersonListSerializer,
    PersonSerializer,
)
from api.services import PersonService


class CanAddNestedSatellites(permissions.BasePermission):
    message = (
        "Creating nested satellites also requires "
        "the permissions to add the corresponding satellites."
    )

    def has_permission(self, request, view):
        if request.method != "POST" or not isinstance(request.data, dict):
            return True

        nested_permissions = {
            "leaderOf": "common.add_partyleadershipstint",
            "leader_of": "common.add_partyleadershipstint",
            "offices": "common.add_officespan",
            "memberOf": "common.add_partymembershipperiod",
            "member_of": "common.add_partymembershipperiod",
        }

        return all(
            not request.data.get(field) or request.user.has_perm(permission)
            for field, permission in nested_permissions.items()
        )


class PersonFilter(serializers.Serializer):
    country = serializers.IntegerField(required=False)


class PersonViewSet(viewsets.ModelViewSet):
    serializer_class = PersonSerializer
    permission_classes = [
        permissions.IsAuthenticated,
        permissions.DjangoModelPermissions,
        CanAddNestedSatellites,
    ]
    http_method_names = ["get", "head", "post", "put", "delete"]

    def get_serializer_class(self):
        if self.action == "list":
            return PersonListSerializer

        if self.action == "retrieve":
            return PersonDetailSerializer

        if self.action == "create":
            return PersonCreateSerializer

        return super().get_serializer_class()

    def get_queryset(self):
        persons = PersonService.queryset.all().order_by("id")

        if self.action == "list" and not self.request.user.is_superuser:
            persons = persons.filter(country__user_settings__user=self.request.user)

        return persons

    def get_object(self):
        """The person with the ID in the URL, or else the one with that source ID."""
        lookup = self.kwargs["pk"]
        persons = self.filter_queryset(self.get_queryset())
        person = persons.filter(pk=lookup).first() if lookup.isdecimal() else None
        if person is None:
            person = get_object_or_404(persons, source_id=lookup)
        self.check_object_permissions(self.request, person)
        PersonService.check_access(self.request.user, person)
        return person

    def filter_queryset(self, queryset):
        persons = super().filter_queryset(queryset)

        if self.action == "list":
            filters = PersonFilter(data=self.request.query_params)
            filters.is_valid(raise_exception=True)
            persons = persons.filter(**filters.validated_data)

        return persons

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        person = serializer.save()

        detail_serializer = PersonDetailSerializer(
            person,
            context=self.get_serializer_context(),
        )

        return Response(
            detail_serializer.data,
            status=status.HTTP_201_CREATED,
        )


router = routers.SimpleRouter()
router.register("person", PersonViewSet, basename="person")
