from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import permissions, serializers, viewsets
from rest_framework.response import Response

from common.models.timeline import TimeFrameModel


class PartyPeriodFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PartyPeriodViewSet(viewsets.GenericViewSet):
    """The periods of people with parties, such as party leadership stints.

    Subclasses name the period model in ``period_model``. The list shows the
    current periods of the people the user may see.
    """

    permission_classes = [permissions.IsAuthenticated]
    period_model: type[TimeFrameModel]

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        return Response(self.get_serializer(rows, many=True).data)

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
        """Select the current period rows to list, one row per period and timeline."""
        return self._list_queryset(self._visible_periods())

    def _visible_periods(self) -> QuerySet:
        periods = self.period_model.objects.all()
        if self.request.user.is_superuser:
            return periods
        return periods.filter(
            subject__person__country__user_settings__user=self.request.user
        )

    def _list_queryset(self, periods: QuerySet) -> QuerySet:
        filters = PartyPeriodFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        person_id = filters.validated_data.get("person")
        party_id = filters.validated_data.get("party")

        periods = periods.covering(timezone.now())
        if person_id is not None:
            periods = periods.filter(subject__person_id=person_id)
        if party_id is not None:
            periods = periods.filter(party_id=party_id)
        return self._period_rows(periods)

    @staticmethod
    def _period_rows(periods: QuerySet) -> QuerySet:
        # the list serializer groups the rows by person, so they are sorted by person
        return periods.order_by("subject__person_id", "id", "timelines__id").values(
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
