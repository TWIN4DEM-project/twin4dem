import os
from typing import Literal

from django.db.models import Max
from rest_framework import serializers

from api.serializers._base import LCCModelSerializer
from common.models import (
    Simulation,
    SimulationLogEntry,
    PathSubmodelInfo,
    VbarSubmodelInfo,
    SubmodelType,
    AggrandisementUnit,
)
from simulator.db import SimulationSnapshotResolver


class SimulationListSerializer(LCCModelSerializer):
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
        if (b := obj.batch.first()) is None:
            return f"random simulation {obj.id}"
        else:
            batch_text = str(b) if b.file_name else f"batch {b}"
            return f"user simulation {obj.id}{os.linesep}{batch_text}"


class SimulationSerializer(SimulationListSerializer):
    max_step_count = serializers.SerializerMethodField()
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
            "max_step_count",
        ]

    def get_max_step_count(self, obj: Simulation):
        b = obj.batch.first()
        if b is None:
            return None
        return AggrandisementUnit.objects.filter(batch=b).aggregate(
            max_step_no=Max("step_no")
        )["max_step_no"]

    def get_params(self, obj: Simulation):
        return SimulationSnapshotResolver(obj).resolve()

    def to_internal_value(self, data):
        return super().to_internal_value(data)

    def to_representation(self, instance):
        representation = super().to_representation(instance)

        if "maxStepCount" in representation and representation["maxStepCount"] is None:
            representation.pop("maxStepCount")

        return representation


SubmodelTypeLiteral = Literal[
    SubmodelType.EXECUTIVE, SubmodelType.LEGISLATIVE, SubmodelType.JUDICIARY
]


class SimulationWithVoteStateSerializer(SimulationSerializer):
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
                obj.log.order_by("-step_no").prefetch_related("submodels").first()
            )
        return cache[obj.pk]

    def get_params(self, obj: Simulation):
        log_entry = self._latest_log(obj)
        if log_entry is None:
            return SimulationSnapshotResolver(obj).resolve()
        return SimulationSnapshotResolver(obj).resolve(
            step_no=log_entry.step_no, valid_at=log_entry.valid_at
        )

    def _get_result(
        self, log_entry: SimulationLogEntry, submodel_type: SubmodelTypeLiteral
    ):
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
