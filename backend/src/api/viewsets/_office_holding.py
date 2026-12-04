from itertools import groupby
from operator import itemgetter

from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import permissions, routers, serializers, viewsets
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from api.serializers import OfficeHoldingListSerializer, OfficeHoldingSerializer
from common.models import OfficeSpan


class OfficeHoldingFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    institution = serializers.IntegerField(required=False)


class OfficeHoldingViewSet(viewsets.GenericViewSet):
    serializer_class = OfficeHoldingSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "head"]

    def get_serializer_class(self):
        if self.action == "list":
            return OfficeHoldingListSerializer
        return super().get_serializer_class()

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
        spans = OfficeSpan.objects.all()
        if not self.request.user.is_superuser:
            spans = spans.filter(
                subject__person__country__user_settings__user=self.request.user
            )
        if self.action == "list":
            return self._list_queryset(spans)
        return self._retrieve_queryset(spans)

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
        return self._office_rows(spans)

    def _retrieve_queryset(self, spans: QuerySet) -> QuerySet:
        try:
            spans = spans.filter(subject__person_id=self.kwargs["pk"])
        except ValueError as error:
            raise NotFound() from error
        return self._office_rows(spans)

    @staticmethod
    def _office_rows(spans: QuerySet) -> QuerySet:
        # groupby in _people_with_offices() needs the rows sorted by person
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
        people = self._people_with_offices()
        return Response(self.get_serializer(people, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        people = self._people_with_offices()
        if people:
            return Response(self.get_serializer(people, many=True).data)
        if OfficeSpan.objects.filter(subject__person_id=kwargs["pk"]).exists():
            raise PermissionDenied()
        raise NotFound()

    def _people_with_offices(self):
        rows = self.filter_queryset(self.get_queryset())
        return [
            {
                "id": person_id,
                "name": (offices := list(group))[0]["person_name"],
                "offices": offices,
            }
            for person_id, group in groupby(rows, key=itemgetter("person_id"))
        ]


router = routers.SimpleRouter()
router.register("office-holding", OfficeHoldingViewSet, basename="office-holding")
