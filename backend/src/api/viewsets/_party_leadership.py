from itertools import groupby
from operator import itemgetter

from caseswitcher import to_snake
from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import permissions, routers, serializers, viewsets
from rest_framework.response import Response

from api.serializers import PartyLeadershipListSerializer
from common.models import PartyLeadershipStint


class PartyLeadershipFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PartyLeadershipViewSet(viewsets.GenericViewSet):
    serializer_class = PartyLeadershipListSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get"]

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


router = routers.SimpleRouter()
router.register(
    "person/party-leadership", PartyLeadershipViewSet, basename="party-leadership"
)
