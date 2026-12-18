from django.db import transaction
from rest_framework import mixins, permissions, routers, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from api.serializers import (
    SimulationListSerializer,
    SimulationPatchSerializer,
    SimulationSerializer,
    SimulationWithVoteStateSerializer,
)
from api.services import EaSimulationBuilder, RandomSimulationBuilder
from common.models import Simulation, UserSettings


class SimulationViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Manage simulation resources and their step vote state."""

    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self):
        return Simulation.objects.filter(
            user_settings__user=self.request.user
        ).order_by("-created_at")

    def get_serializer_class(self):
        match self.action:
            case "list":
                return SimulationListSerializer
            case "partial_update":
                return SimulationPatchSerializer
            case "retrieve" if self._is_truthy(
                self.request.query_params.get("withHistoricVotes", "")
            ):
                return SimulationWithVoteStateSerializer
            case _:
                return SimulationSerializer

    @staticmethod
    def _is_truthy(value: str) -> bool:
        return value.lower() in ("true", "1", "yes")

    def partial_update(self, request, *args, **kwargs):
        super().partial_update(request, *args, **kwargs)
        sim_id = kwargs.get(self.lookup_url_kwarg or self.lookup_field)
        return Response(
            {"detail": f"simulation {sim_id} updated"},
            status=status.HTTP_202_ACCEPTED,
        )

    @transaction.atomic
    def perform_create(self, serializer):
        try:
            user_settings = UserSettings.objects.get(user=self.request.user)
        except UserSettings.DoesNotExist:
            raise PermissionDenied("User settings not found")

        ea_assessments = getattr(serializer, "ea_assessments", None)
        if ea_assessments is not None:
            EaSimulationBuilder(user_settings).create(serializer, ea_assessments)
            return

        RandomSimulationBuilder(user_settings).create(serializer)


router = routers.SimpleRouter()
router.register("simulation", SimulationViewSet, basename="simulation")
