from rest_framework import mixins, permissions, routers, viewsets

from api.serializers import VirtualTimelineSerializer
from common.models import VirtualTimeline


class VirtualTimelineViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = VirtualTimelineSerializer
    permission_classes = [
        permissions.IsAuthenticated,
        permissions.DjangoModelPermissions,
    ]

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
        timelines = VirtualTimeline.objects.order_by("id")
        if self.request.user.is_superuser:
            return timelines
        return timelines.filter(user_settings__user=self.request.user)


router = routers.SimpleRouter()
router.register("timeline", VirtualTimelineViewSet, basename="timeline")
