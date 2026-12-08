from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import permissions, serializers, viewsets
from rest_framework.response import Response

from common.models.timeline import TimeFrameModel


class PartyTimeFrameFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PartyTimeFrameViewSet(viewsets.GenericViewSet):
    """The time frames that link people to parties, such as party leadership stints.

    Subclasses name the time frame model in ``time_frame_model``. The list shows
    the current time frames of the people the user may see.
    """

    permission_classes = [permissions.IsAuthenticated]
    time_frame_model: type[TimeFrameModel]

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        return Response(self.get_serializer(rows, many=True).data)

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
        """Select the current rows to list, one row per time frame and timeline."""
        return self._list_queryset(self._visible_time_frames())

    def _visible_time_frames(self) -> QuerySet:
        time_frames = self.time_frame_model.objects.all()
        if self.request.user.is_superuser:
            return time_frames
        return time_frames.filter(
            subject__person__country__user_settings__user=self.request.user
        )

    def _list_queryset(self, time_frames: QuerySet) -> QuerySet:
        filters = PartyTimeFrameFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        person_id = filters.validated_data.get("person")
        party_id = filters.validated_data.get("party")

        time_frames = time_frames.covering(timezone.now())
        if person_id is not None:
            time_frames = time_frames.filter(subject__person_id=person_id)
        if party_id is not None:
            time_frames = time_frames.filter(party_id=party_id)
        return self._time_frame_rows(time_frames)

    @staticmethod
    def _time_frame_rows(time_frames: QuerySet) -> QuerySet:
        # the list serializer groups the rows by person, so they are sorted by person
        return time_frames.order_by("subject__person_id", "id", "timelines__id").values(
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
