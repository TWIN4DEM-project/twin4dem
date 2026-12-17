from typing import Literal

from rest_framework import serializers

from api.serializers._base import LCCModelSerializer
from common.models import (
    PathSubmodelInfo,
    Simulation,
    SimulationLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)
from simulator.db import SimulationSnapshotResolver


class SimulationListSerializer(LCCModelSerializer):
    """Serialize summary simulation metadata for list views."""

    label = serializers.SerializerMethodField()

    class Meta:
        model = Simulation
        fields = [
            "id",
            "status",
            "current_step",
            "created_at",
            "updated_at",
            "label",
        ]

    def get_label(self, obj: Simulation):
        return f"random simulation {obj.id}"


class SimulationSerializer(SimulationListSerializer):
    """Serialize full simulation details with dynamically resolved params."""

    params = serializers.SerializerMethodField()

    class Meta:
        model = Simulation
        fields = [
            "id",
            "created_at",
            "updated_at",
            "status",
            "current_step",
            "office_retention_sensitivity",
            "social_influence_susceptibility",
            "params",
            "label",
        ]

    def get_params(self, obj: Simulation):
        return SimulationSnapshotResolver(obj).resolve()


SubmodelTypeLiteral = Literal[
    SubmodelType.EXECUTIVE, SubmodelType.LEGISLATIVE, SubmodelType.JUDICIARY
]


class SimulationWithVoteStateSerializer(SimulationSerializer):
    """Serialize simulation details alongside the latest step's vote results."""

    results = serializers.SerializerMethodField()

    class Meta(SimulationSerializer.Meta):
        model = Simulation
        fields = SimulationSerializer.Meta.fields + ["results"]

    def _latest_log(self, obj: Simulation) -> SimulationLogEntry | None:
        cache = getattr(self, "_cached_logs", None)
        if cache is None:
            cache = {}
            self._cached_logs = cache
        if obj.pk not in cache:
            cache[obj.pk] = (
                SimulationLogEntry.objects.filter(step__simulation=obj)
                .select_related("step")
                .prefetch_related("submodels")
                .order_by("-step__step_no")
                .first()
            )
        return cache[obj.pk]

    def get_params(self, obj: Simulation):
        """Resolve branch parameters at the latest logged step or start date.

        :param obj: Simulation instance being serialized.
        :returns: Ordered branch parameter payloads for the active snapshot.
        """
        log_entry = self._latest_log(obj)
        if log_entry is None:
            return SimulationSnapshotResolver(obj).resolve()
        return SimulationSnapshotResolver(obj).resolve(
            step_no=log_entry.step.step_no,
            simulation_timestamp=log_entry.step.simulation_timestamp,
        )

    @staticmethod
    def _get_result(log_entry: SimulationLogEntry, submodel_type: SubmodelTypeLiteral):
        for submodel in log_entry.submodels.all():
            if submodel.submodel_type == submodel_type:
                additional_info: VbarSubmodelInfo | PathSubmodelInfo = (
                    submodel.additional_info
                )
                result = {
                    "approved": submodel.approved,
                    "votes": additional_info.votes,
                }

                if isinstance(additional_info, VbarSubmodelInfo):
                    result["vbar"] = additional_info.vbar
                    result["type"] = (
                        "parliament"
                        if submodel.submodel_type == SubmodelType.LEGISLATIVE
                        else "court"
                    )
                else:
                    result["path"] = additional_info.path
                    result["type"] = "cabinet"

                return result

    def get_results(self, obj: Simulation):
        log_entry = self._latest_log(obj)
        if log_entry is None:
            return []

        cabinet = self._get_result(log_entry, SubmodelType.EXECUTIVE)
        parliament = self._get_result(log_entry, SubmodelType.LEGISLATIVE)
        court = self._get_result(log_entry, SubmodelType.JUDICIARY)

        return [result for result in [cabinet, parliament, court] if result is not None]


class SimulationPatchSerializer(LCCModelSerializer):
    """Validate partial simulation status updates."""

    class Meta:
        model = Simulation
        fields = ["status"]

    def validate(self, attrs):
        unexpected = set(self.initial_data.keys()) - {"status"}
        if unexpected:
            raise serializers.ValidationError(
                {key: "not allowed to update field" for key in unexpected}
            )
        return attrs
