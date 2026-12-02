from django.db.models import Prefetch
from django.utils import timezone
from rest_framework import permissions, routers, viewsets
from rest_framework.response import Response

from api.serializers import OfficeHoldingListSerializer
from common.models import OfficeSpan, Person


class OfficeHoldingViewSet(viewsets.GenericViewSet):
    serializer_class = OfficeHoldingListSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get"]

    def get_queryset(self):
        people = Person.objects.order_by("id")
        if not self.request.user.is_superuser:
            people = people.filter(country__user_settings__user=self.request.user)
        current_spans = OfficeSpan.objects.covering(timezone.now()).prefetch_related(
            "timelines"
        )
        return (
            people.filter(offices__spans__isnull=False)
            .distinct()
            .prefetch_related(
                Prefetch(
                    "offices__spans", queryset=current_spans, to_attr="current_spans"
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
        return Response(self.get_serializer(people, many=True).data)


router = routers.SimpleRouter()
router.register("office-holding", OfficeHoldingViewSet, basename="office-holding")
