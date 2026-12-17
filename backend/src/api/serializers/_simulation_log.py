"""Serializers for simulation execution log and submodel vote summaries."""

from rest_framework import serializers

from api.serializers._base import LCCModelSerializer
from common.models import SimulationLogEntry, SimulationSubmodelLogEntry


class SimulationSubmodelLogSerializer(LCCModelSerializer):
    """Serialize an individual submodel decision with aggregated vote counts."""

    votes_for = serializers.SerializerMethodField()
    abstentions = serializers.SerializerMethodField()
    votes_against = serializers.SerializerMethodField()

    class Meta:
        """Serializer model and field mapping."""

        model = SimulationSubmodelLogEntry
        fields = [
            "submodel_type",
            "approved",
            "votes_for",
            "votes_against",
            "abstentions",
        ]

    def get_votes_for(self, obj: SimulationSubmodelLogEntry) -> int:
        """Count affirmative votes recorded for the submodel step.

        :param obj: Submodel log entry being serialized.
        :returns: Total count of votes equal to ``1``.
        """
        return sum(1 for label in obj.additional_info.votes.values() if label == 1)

    def get_votes_against(self, obj: SimulationSubmodelLogEntry) -> int:
        """Count dissenting votes recorded for the submodel step.

        :param obj: Submodel log entry being serialized.
        :returns: Total count of votes equal to ``0``.
        """
        return sum(1 for label in obj.additional_info.votes.values() if label == 0)

    def get_abstentions(self, obj: SimulationSubmodelLogEntry) -> int:
        """Count abstentions recorded for the submodel step.

        :param obj: Submodel log entry being serialized.
        :returns: Total count of ``None`` votes.
        """
        return sum(1 for label in obj.additional_info.votes.values() if label is None)


class SimulationLogSerializer(LCCModelSerializer):
    """Serialize a step log entry alongside its simulation and step identity."""

    simulation_id = serializers.IntegerField(
        source="step.simulation_id", read_only=True
    )
    step_no = serializers.IntegerField(source="step.step_no", read_only=True)
    submodel_results = serializers.SerializerMethodField()

    class Meta:
        """Serializer model and field mapping."""

        model = SimulationLogEntry
        fields = [
            "simulation_id",
            "step_no",
            "approved",
            "last_decision_type",
            "aggrandisement_path",
            "submodel_results",
        ]

    def get_submodel_results(self, obj: SimulationLogEntry) -> list[dict]:
        """Serialize all submodel log entries associated with ``obj``.

        :param obj: Step log entry being serialized.
        :returns: Serialized submodel vote summaries.
        """
        return SimulationSubmodelLogSerializer(obj.submodels, many=True).data
