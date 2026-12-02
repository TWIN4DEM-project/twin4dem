from django.db.models import Prefetch
from django.utils import timezone
from rest_framework import permissions, routers, serializers, viewsets
from rest_framework.response import Response

from api.serializers import OfficeHoldingListSerializer
from common.models import OfficeSpan, Person


class OfficeHoldingFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    institution = serializers.IntegerField(required=False)


class OfficeHoldingViewSet(viewsets.GenericViewSet):
    serializer_class = OfficeHoldingListSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get"]

    def get_queryset(self):
        people = Person.objects.order_by("id")
        if not self.request.user.is_superuser:
            people = people.filter(country__user_settings__user=self.request.user)
        current_spans = OfficeSpan.objects.covering(timezone.now())
        if self.action == "list":
            filters = OfficeHoldingFilter(data=self.request.query_params)
            filters.is_valid(raise_exception=True)
            person = filters.validated_data.get("person")
            institution = filters.validated_data.get("institution")
            if person is not None:
                people = people.filter(id=person)
            if institution is not None:
                # people who ever held an office there; list() drops the past ones
                people = people.filter(offices__spans__institution=institution)
                current_spans = current_spans.filter(institution=institution)
        return (
            people.filter(offices__spans__isnull=False)
            .distinct()
            .prefetch_related(
                Prefetch(
                    "offices__spans",
                    queryset=current_spans.prefetch_related("timelines"),
                    to_attr="current_spans",
                )
            )
        )

    def list(self, request, *args, **kwargs):
        people = list(self.filter_queryset(self.get_queryset()))
        for person in people:
            spans = [
                span for office in person.offices.all() for span in office.current_spans
            ]
            person.current_office = sorted(spans, key=lambda span: span.id)
        if "institution" in request.query_params:
            # only the people who hold an office there right now
            people = [person for person in people if person.current_office]
        return Response(self.get_serializer(people, many=True).data)


router = routers.SimpleRouter()
router.register("office-holding", OfficeHoldingViewSet, basename="office-holding")
