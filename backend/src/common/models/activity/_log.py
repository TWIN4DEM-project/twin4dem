"""Simulation step execution log models and submodel info schemas."""

from typing import Optional, Union

from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django_pydantic_field import SchemaField
from pydantic import BaseModel

from ..runtime import SimulationStep


class AggrandisementPathType(models.TextChoices):
    """Institutional paths available for executive aggrandisement."""

    DECREE = "decree"
    LEGISLATIVE_ACT = "legislative act"


class SubmodelType(models.TextChoices):
    """Simulation submodel branches evaluated during a step."""

    EXECUTIVE = "executive"
    LEGISLATIVE = "legislative"
    JUDICIARY = "judiciary"


class SimulationLogEntry(models.Model):
    """Record the overall outcome of a single executed simulation step.

    Links one-to-one with :class:`SimulationStep` so step identity and its
    simulation timeline timestamp live in a single authoritative table while
    ``created_at`` records the audit timestamp of outcome persistence.
    """

    id = models.BigAutoField(primary_key=True)
    step = models.OneToOneField(
        to=SimulationStep, on_delete=models.CASCADE, related_name="log_entry"
    )
    approved = models.BooleanField(null=False)
    last_decision_type = models.CharField(
        choices=SubmodelType.choices, null=True, blank=True, default=None
    )
    aggrandisement_path = models.CharField(
        choices=AggrandisementPathType.choices, null=True, blank=True, default=None
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs) -> None:
        """Validate choices and uniqueness before persisting the log entry.

        :raises ValidationError: If field validation fails.
        """
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        """Database table mapping for simulation logs."""

        db_table = "simulation_log"


class SubmodelLogEntryInfoBase(BaseModel):
    """Base schema storing agent votes recorded by a submodel."""

    votes: dict[str, Optional[int]]


class VbarSubmodelInfo(SubmodelLogEntryInfoBase):
    """Schema for legislative and judiciary submodel outcomes."""

    vbar: float


class PathSubmodelInfo(SubmodelLogEntryInfoBase):
    """Schema for executive submodel outcomes and selected path."""

    path: Optional[str]


class SimulationSubmodelLogEntry(models.Model):
    """Record an individual submodel decision within a simulation step log."""

    id = models.BigAutoField(primary_key=True)
    log_entry = models.ForeignKey(
        to=SimulationLogEntry, on_delete=models.CASCADE, related_name="submodels"
    )
    submodel_type = models.CharField(choices=SubmodelType.choices, null=False)
    approved = models.BooleanField(null=False)
    additional_info = SchemaField(
        schema=Union[PathSubmodelInfo, VbarSubmodelInfo], null=False
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Database constraints and JSON GIN index for submodel logs."""

        db_table = "simulation_submodel_log"
        constraints = [
            models.UniqueConstraint(
                name="uq_simulation_submodel_log_log_entry_submodel_type",
                fields=["log_entry", "submodel_type"],
            )
        ]
        indexes = [GinIndex(name="ix_ssl_additional_info", fields=["additional_info"])]
