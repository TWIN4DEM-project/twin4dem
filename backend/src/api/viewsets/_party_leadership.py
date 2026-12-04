from itertools import groupby
from operator import itemgetter

from caseswitcher import to_snake
from django.db.models import F, QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import authentication, permissions, routers, serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from api.serializers import (
    PartyLeadershipDetailSerializer,
    PartyLeadershipListSerializer,
)
from common.models import PartyLeadershipStint, Person


class PartyLeadershipFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PartyLeadershipPath(serializers.Serializer):
    """The person addressed by the detail route, taken from the URL path."""

    person = serializers.IntegerField()


class SessionAuthenticationWithChallenge(authentication.SessionAuthentication):
    """Session authentication that declares a ``WWW-Authenticate`` header.

    DRF answers an anonymous request with 401 only when the authenticator
    declares that header. Plain session authentication declares none, which is
    why every other endpoint of the API answers 403 instead.
    """

    def authenticate_header(self, request):
        return "Session"


class PartyLeadershipViewSet(viewsets.GenericViewSet):
    authentication_classes = [SessionAuthenticationWithChallenge]
    serializer_class = PartyLeadershipListSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "head"]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return PartyLeadershipDetailSerializer
        return PartyLeadershipListSerializer

    def get_queryset(self):
        stints = PartyLeadershipStint.objects.all()
        if not self.request.user.is_superuser:
            stints = stints.filter(
                subject__person__country__user_settings__user=self.request.user
            )
        return self._list_queryset(stints)

    def _list_queryset(self, stints: QuerySet) -> QuerySet:
        data = {
            to_snake(key): value for key, value in self.request.query_params.items()
        }

        filters = PartyLeadershipFilter(data=data)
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
        person = self._visible_person()
        leader_of = self._stint_rows(person.leadership_stints)
        person_entry = {
            "id": person.id,
            "name": person.name,
            "leader_of": leader_of,
        }
        return Response(self.get_serializer(person_entry).data)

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


router = routers.SimpleRouter()
router.register(
    "person/party-leadership", PartyLeadershipViewSet, basename="party-leadership"
)
