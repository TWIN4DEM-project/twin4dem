from rest_framework.decorators import api_view, schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.schemas import AutoSchema

from common.models import Simulation, SimulationLogEntry, UserSettings
from .serializers import SimulationLogSerializer, UserSettingsSerializer


@api_view(["GET"])
@schema(AutoSchema)
def list_settings(req):
    """List all settings for the current user."""
    qs = UserSettings.objects.filter(user=req.user)
    serializer = UserSettingsSerializer(qs, many=True, context={"view": "list"})
    return Response(serializer.data)


@api_view(["GET"])
@schema(AutoSchema)
def get_settings(req, settings_id):
    """Retrieve individual settings for the current user by ID."""
    try:
        qs = UserSettings.objects.get(id=settings_id)
        serializer = UserSettingsSerializer(qs, many=False)
        return Response(serializer.data)
    except UserSettings.DoesNotExist:
        raise NotFound()


@api_view(["GET"])
@schema(AutoSchema)
def get_simulation_log(req, simulation_id):
    """Retrieve the results of the last N steps of a simulation.

    :param req: Incoming HTTP request with optional ``max_steps`` query
        parameter.
    :param simulation_id: Primary key of the target simulation.
    :returns: Serialized log entries ordered from newest step to oldest.
    :raises NotFound: If no simulation matches ``simulation_id``.
    """
    max_steps = int(req.query_params.get("max_steps", 20))
    if not Simulation.objects.filter(pk=simulation_id).exists():
        raise NotFound(detail=f"simulation {simulation_id} not found")
    qs = (
        SimulationLogEntry.objects.filter(step__simulation_id=simulation_id)
        .select_related("step")
        .prefetch_related("submodels")
        .order_by("-step__step_no")[:max_steps]
    )
    serializer = SimulationLogSerializer(qs, many=True)
    return Response(serializer.data)
