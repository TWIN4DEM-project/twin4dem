from itertools import groupby
from operator import itemgetter

from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import permissions, routers, serializers, viewsets
from rest_framework.response import Response

from api.serializers import OfficeHoldingListSerializer
from common.models import OfficeSpan


class OfficeHoldingFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    institution = serializers.IntegerField(required=False)


class OfficeHoldingViewSet(viewsets.GenericViewSet):
    serializer_class = OfficeHoldingListSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get"]

    def get_queryset(self):
        spans = OfficeSpan.objects.all()
        if not self.request.user.is_superuser:
            spans = spans.filter(
                subject__person__country__user_settings__user=self.request.user
            )
        if self.action == "list":
            return self._list_queryset(spans)
        return spans

    def _list_queryset(self, spans: QuerySet) -> QuerySet:
        filters = OfficeHoldingFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        person = filters.validated_data.get("person")
        institution = filters.validated_data.get("institution")
        spans = spans.covering(timezone.now())
        if person is not None:
            spans = spans.filter(subject__person_id=person)
        if institution is not None:
            spans = spans.filter(institution_id=institution)
        # groupby in list() needs the rows sorted by person
        return spans.order_by("subject__person_id", "id", "timelines__id").values(
            "id",
            "role",
            "is_head",
            "institution_id",
            person_id=F("subject__person_id"),
            person_name=F("subject__person__name"),
            timeline=F("timelines__label"),
        )

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        people = [
            {
                "id": person_id,
                "name": (offices := list(group))[0]["person_name"],
                "current_office": offices,
            }
            for person_id, group in groupby(rows, key=itemgetter("person_id"))
        ]
        return Response(self.get_serializer(people, many=True).data)


router = routers.SimpleRouter()
router.register("office-holding", OfficeHoldingViewSet, basename="office-holding")
