from itertools import groupby
from operator import itemgetter

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, routers, serializers, status, viewsets
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response

from api.serializers import (
    PartyLeadershipDetailSerializer,
    PartyLeadershipListSerializer,
    PartyLeadershipStintCreateSerializer,
)
from common.models import PartyLeadership, PartyLeadershipStint, Person


class PartyLeadershipConflict(APIException):
    """A leadership stint to add overlaps one the person already holds.

    The detail carries the messages of the model's time frame validation.
    """

    status_code = status.HTTP_409_CONFLICT
    default_code = "party_leadership_conflict"


class PartyLeadershipFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PartyLeadershipPath(serializers.Serializer):
    """The person addressed by the detail route, taken from the URL path."""

    person = serializers.IntegerField()


class PartyLeadershipViewSet(viewsets.GenericViewSet):
    serializer_class = PartyLeadershipListSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "head", "post"]

    def get_serializer_class(self):
        if self.action == "create":
            return PartyLeadershipStintCreateSerializer
        return PartyLeadershipListSerializer

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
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

    def _stint_rows(self, stints: QuerySet) -> QuerySet:
        # groupby in list() needs the rows sorted by person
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

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        people = [
            {
                "id": person_id,
                "name": (stints := list(group))[0]["person_name"],
                "current_leader_of": stints,
            }
            for person_id, group in groupby(rows, key=itemgetter("person_id"))
        ]
        return Response(self.get_serializer(people, many=True).data)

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
        return Response(self._career(self._visible_person()))

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Add leadership stints to a person by their ID.

        The response is the one of :meth:`retrieve`: every stint the person
        holds or has held, the stints just added included. Either all stints
        of the request are saved, or none.

        .. note::
           The stints join the person's single leadership record, which is
           created with the first stint. An error found without touching the
           model, such as a stint that ends before it starts, answers 400.
           A stint overlapping one the person already holds is rejected by the
           time frame validation of the model and answers 409, with the
           messages of that validation.
        """
        person = self._visible_person()
        stints = self.get_serializer(data=request.data, many=True, allow_empty=False)
        stints.is_valid(raise_exception=True)
        leadership, _ = PartyLeadership.objects.get_or_create(person=person)
        for attrs in stints.validated_data:
            self._occupy(leadership, attrs)
        return Response(self._career(person), status=status.HTTP_201_CREATED)

    def _occupy(self, leadership: PartyLeadership, attrs: dict) -> None:
        try:
            PartyLeadershipStint.objects.occupy(leadership, **attrs)
        except DjangoValidationError as e:
            raise PartyLeadershipConflict({"detail": e.messages}) from e

    def _career(self, person: Person) -> dict:
        leader_of = self._stint_rows(person.leadership_stints)
        person_entry = {"id": person.id, "name": person.name, "leader_of": leader_of}
        return PartyLeadershipDetailSerializer(person_entry).data

    def _visible_person(self) -> Person:
        people = Person.objects.select_related("country__user_settings")
        person = get_object_or_404(people, pk=self._person_id())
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
