from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, routers, serializers, status, viewsets
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response

from api.serializers import (
    PartyLeadershipCreateSerializer,
    PartyLeadershipDetailSerializer,
    PartyLeadershipListSerializer,
)
from common.models import PartyLeadershipStint, Person


class PartyLeadershipError(APIException):
    """A request to add leadership stints to a person is rejected.

    The detail is the error body containing the person's ID and a message.
    """

    default_code = "party_leadership_error"

    def __init__(self, person_id: int, messages: list[str], status_code: int):
        super().__init__(" ".join(messages))
        # DRF turns every scalar detail into text, so the ID is added afterwards
        self.detail = {"personId": person_id, "message": self.detail}
        self.status_code = status_code


class PartyLeadershipFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PartyLeadershipPath(serializers.Serializer):
    """The person addressed by the detail route, taken from the URL path."""

    person = serializers.IntegerField()


class PartyLeadershipViewSet(viewsets.GenericViewSet):
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "head", "post"]
    action_serializers = {
        "list": PartyLeadershipListSerializer,
        "retrieve": PartyLeadershipDetailSerializer,
        "create": PartyLeadershipCreateSerializer,
    }

    @classmethod
    def _messages(cls, errors) -> list[str]:
        if isinstance(errors, dict):
            errors = list(errors.values())
        if isinstance(errors, list):
            return [message for error in errors for message in cls._messages(error)]
        return [str(errors)]

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Add leadership stints to a person.

        If successful, the response is the same as calling :meth:`retrieve`
        after calling this method. In terms of behavior, all database operations
        are performed within the same transaction with all-or-nothing semantics.

        .. note::
           We enforce a single leadership record per person. The leadership
           record is created when the first leadership stint is recorded for
           that person. When a leadership stint cannot be created because of
           a client error (period end is before period start, for example) then
           a 400 response is returned. When the error is determined by
           complex model validation constraints, a 409 is returned. Both responses carry
           the person's ID and a message with every error.
        """
        person = self._visible_person()
        stints = self.get_serializer(data=request.data)
        if not stints.is_valid():
            raise PartyLeadershipError(
                person.id, self._messages(stints.errors), status.HTTP_400_BAD_REQUEST
            )
        self._save(stints, person)
        career = self.get_serializer(self._career(person))
        return Response(career.data, status=status.HTTP_201_CREATED)

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        return Response(self.get_serializer(rows, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        """Get party leadership career of a person by their ID.

        Unlike :meth:`list`, this method returns all leadership stints of a
        person, not just the current ones. An unknown person ID returns a
        'not found' status, while a person ID that the current user should not
        have access to returns 403.

        .. note::
           A person id that is not a number answers 400, because the object
           lookup provided by DRF cannot validate the path parameter.
        """
        career = self._career(self._visible_person())
        return Response(self.get_serializer(career).data)

    def get_serializer_class(self):
        return self.action_serializers[self.action]

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
        """Select the current stint rows to list, or the people to address.

        :meth:`list` takes the current stints of the people the user may see,
        one row per stint and timeline. :meth:`retrieve` and :meth:`create`
        address any person; :meth:`_visible_person` answers 403 for a person
        the user may not see, rather than 404.
        """
        if self.action != "list":
            return Person.objects.select_related("country__user_settings")

        stints = PartyLeadershipStint.objects.all()
        if not self.request.user.is_superuser:
            stints = stints.filter(
                subject__person__country__user_settings__user=self.request.user
            )
        return self._list_queryset(stints)

    def _list_queryset(self, stints: QuerySet) -> QuerySet:
        filters = PartyLeadershipFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        person_id = filters.validated_data.get("person")
        party_id = filters.validated_data.get("party")

        stints = stints.covering(timezone.now())
        if person_id is not None:
            stints = stints.filter(subject__person_id=person_id)
        if party_id is not None:
            stints = stints.filter(party_id=party_id)
        return self._stint_rows(stints)

    @staticmethod
    def _stint_rows(stints: QuerySet) -> QuerySet:
        # the list serializer groups the rows by person, so they are sorted by person
        return stints.order_by("subject__person_id", "id", "timelines__id").values(
            "id",
            "valid_from",
            "valid_to",
            "party_id",
            party_name=F("party__label"),
            timeline_id=F("timelines__id"),
            timeline=F("timelines__label"),
            person_id=F("subject__person_id"),
            person_name=F("subject__person__name"),
        )

    def _career(self, person: Person) -> dict:
        leader_of = self._stint_rows(person.leadership_stints)
        return {"id": person.id, "name": person.name, "leader_of": leader_of}

    @staticmethod
    def _save(stints: PartyLeadershipCreateSerializer, person: Person) -> None:
        try:
            stints.save(person=person)
        except DjangoValidationError as e:
            raise PartyLeadershipError(
                person.id, e.messages, status.HTTP_409_CONFLICT
            ) from e

    def _visible_person(self) -> Person:
        person = get_object_or_404(self.get_queryset(), pk=self._person_id())
        user = self.request.user
        if user.is_superuser or person.country.user_settings.user_id == user.id:
            return person
        raise PermissionDenied

    def _person_id(self) -> int:
        path = PartyLeadershipPath(data={"person": self.kwargs["pk"]})
        path.is_valid(raise_exception=True)
        return path.validated_data["person"]


class PartyLeadershipRouter(routers.SimpleRouter):
    """`POST` addresses a person, so the detail route maps it to `create`."""

    list_route, dynamic_list, detail_route, dynamic_detail = routers.SimpleRouter.routes

    routes = [
        list_route._replace(mapping={"get": "list"}),
        dynamic_list,
        detail_route._replace(mapping={"get": "retrieve", "post": "create"}),
        dynamic_detail,
    ]


router = PartyLeadershipRouter()
router.register(
    "person/party-leadership", PartyLeadershipViewSet, basename="party-leadership"
)
