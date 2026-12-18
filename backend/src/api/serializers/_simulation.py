"""Serializers for simulation resources and historic vote snapshots."""

from typing import Literal

import pydantic
from pydantic import BaseModel
from rest_framework import serializers

from api.serializers._base import LCCModelSerializer
from api.services._ea_archive import parse_ea_archive
from common.models import (
    FixedDeltaGeneratorKwargs,
    PathSubmodelInfo,
    Simulation,
    SimulationLogEntry,
    SubmodelType,
    VbarSubmodelInfo,
)
from simulator.db import SimulationSnapshotResolver


class TimestampGeneratorKwargsField(serializers.Field):
    """Serialize and validate ``FixedDeltaGeneratorKwargs`` payloads."""

    def to_internal_value(self, data):
        """Validate incoming kwargs against ``FixedDeltaGeneratorKwargs``.

        :param data: Raw JSON object or ``None`` from the request body.
        :returns: Validated :class:`FixedDeltaGeneratorKwargs` or ``None``.
        :raises ValidationError: If ``data`` fails schema validation.
        """
        if data is None:
            return None
        try:
            return FixedDeltaGeneratorKwargs.model_validate(data)
        except pydantic.ValidationError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def to_representation(self, value):
        """Convert a stored Pydantic kwargs instance into a JSON-ready dict.

        :param value: Stored kwargs model instance, dict, or ``None``.
        :returns: JSON-serializable dict or ``None``.
        """
        if value is None:
            return None
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        return value


class SimulationListSerializer(LCCModelSerializer):
    """Serialize summary simulation metadata for list views."""

    label = serializers.SerializerMethodField()
    timestamp_generator_kwargs = TimestampGeneratorKwargsField(
        required=False, allow_null=True
    )

    class Meta:
        """Serializer model and field mapping."""

        model = Simulation
        fields = [
            "id",
            "status",
            "current_step",
            "created_at",
            "updated_at",
            "simulation_start_date",
            "timestamp_generator",
            "timestamp_generator_kwargs",
            "step_count",
            "label",
        ]
        read_only_fields = ["step_count"]

    def get_label(self, obj: Simulation) -> str:
        """Build the display label for a simulation entry.

        :param obj: Simulation instance being serialized.
        :returns: Human-readable simulation label.
        """
        return f"random simulation {obj.id}"


class SimulationSerializer(SimulationListSerializer):
    """Serialize full simulation details with dynamically resolved params."""

    params = serializers.SerializerMethodField()
    file = serializers.FileField(write_only=True, required=False)

    class Meta(SimulationListSerializer.Meta):
        """Serializer model and detail field mapping."""

        model = Simulation
        fields = [
            "id",
            "created_at",
            "updated_at",
            "status",
            "current_step",
            "office_retention_sensitivity",
            "social_influence_susceptibility",
            "simulation_start_date",
            "timestamp_generator",
            "timestamp_generator_kwargs",
            "step_count",
            "params",
            "label",
            "file",
        ]
        read_only_fields = ["step_count"]

    def validate(self, attrs):
        """Validate an optional EA assessment archive upload when provided.

        :param attrs: Field-validated serializer attributes.
        :returns: Validated attributes without the transient ``file`` key.
        :raises ValidationError: If the uploaded zip archive is invalid.
        """
        uploaded_file = attrs.pop("file", None)
        self.ea_assessments = None
        if uploaded_file is not None:
            try:
                self.ea_assessments = parse_ea_archive(uploaded_file)
            except ValueError as exc:
                raise serializers.ValidationError({"file": str(exc)}) from exc
        return attrs

    def get_params(self, obj: Simulation):
        """Resolve branch parameters at the latest step or start date.

        :param obj: Simulation instance being serialized.
        :returns: Ordered branch parameter payloads for the active snapshot.
        """
        return SimulationSnapshotResolver(obj).resolve()


SubmodelTypeLiteral = Literal[
    SubmodelType.EXECUTIVE, SubmodelType.LEGISLATIVE, SubmodelType.JUDICIARY
]


class SimulationWithVoteStateSerializer(SimulationSerializer):
    """Serialize simulation details alongside the latest step's vote results."""

    results = serializers.SerializerMethodField()
    simulation_timestamp = serializers.SerializerMethodField()

    class Meta(SimulationSerializer.Meta):
        """Serializer model and historic-vote field mapping."""

        model = Simulation
        fields = SimulationSerializer.Meta.fields + ["results", "simulation_timestamp"]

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
        """Return serialized submodel vote outcomes for the latest logged step.

        :param obj: Simulation instance being serialized.
        :returns: List of submodel result payloads, or empty list if unstepped.
        """
        log_entry = self._latest_log(obj)
        if log_entry is None:
            return []

        cabinet = self._get_result(log_entry, SubmodelType.EXECUTIVE)
        parliament = self._get_result(log_entry, SubmodelType.LEGISLATIVE)
        court = self._get_result(log_entry, SubmodelType.JUDICIARY)

        return [result for result in [cabinet, parliament, court] if result is not None]

    def get_simulation_timestamp(self, obj: Simulation) -> str | None:
        """Return the ISO-8601 timestamp of the latest logged simulation step.

        :param obj: Simulation instance being serialized.
        :returns: ISO-8601 timestamp string, or ``None`` if no steps are logged.
        """
        log_entry = self._latest_log(obj)
        if log_entry is None:
            return None
        return log_entry.step.simulation_timestamp.isoformat()


class SimulationPatchSerializer(LCCModelSerializer):
    """Validate partial simulation status updates."""

    class Meta:
        """Serializer model and patchable field mapping."""

        model = Simulation
        fields = ["status"]

    def validate(self, attrs):
        """Reject partial updates containing fields other than ``status``.

        :param attrs: Validated serializer attributes.
        :returns: Unmodified ``attrs`` when valid.
        :raises ValidationError: If unexpected keys are present in input data.
        """
        unexpected = set(self.initial_data.keys()) - {"status"}
        if unexpected:
            raise serializers.ValidationError(
                {key: "not allowed to update field" for key in unexpected}
            )
        return attrs
