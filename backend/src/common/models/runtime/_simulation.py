"""Runtime simulation configuration model."""

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django_pydantic_field import SchemaField

from ..timeline import VirtualTimeline
from ..world import (
    Country,
    UserSettings,
)
from ._defaults import default_simulation_start_date
from ._generator_kwargs import FixedDeltaGeneratorKwargs

_MIN_STEP_COUNT = 1
_MIN_RETENTION_SENSITIVITY = 5.0
_MIN_SUSCEPTIBILITY = 0.0
_MAX_SUSCEPTIBILITY = 1.0
_DEFAULT_TIMESTAMP_GENERATOR = "simulator.timestamps.FixedDeltaTimestampGenerator"


class Simulation(models.Model):
    """Store a simulation's world context, timeline, and execution settings.

    Tracks the owning :class:`UserSettings`, simulated :class:`Country`,
    :class:`VirtualTimeline`, start date, step-timestamp generator strategy and
    keyword arguments, and execution progress.

    :cvar Status: Allowed lifecycle states for a simulation run.
    """

    class Status(models.TextChoices):
        """Lifecycle states for a simulation."""

        NEW = "new"
        RUNNING = "running"
        COMPLETE = "complete"
        ERROR = "error"

    id = models.AutoField(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status = models.CharField(choices=Status.choices, default=Status.NEW)
    current_step = models.PositiveBigIntegerField(default=0)
    office_retention_sensitivity = models.FloatField(default=_MIN_RETENTION_SENSITIVITY)
    social_influence_susceptibility = models.FloatField(default=0.5)
    simulation_start_date = models.DateField(default=default_simulation_start_date)
    timestamp_generator = models.CharField(
        max_length=255, null=True, blank=True, default=_DEFAULT_TIMESTAMP_GENERATOR
    )
    timestamp_generator_kwargs = SchemaField(
        schema=FixedDeltaGeneratorKwargs, null=True, blank=True, default=None
    )
    step_count = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        default=None,
        validators=[MinValueValidator(_MIN_STEP_COUNT)],
    )

    user_settings = models.ForeignKey(
        to=UserSettings, on_delete=models.CASCADE, related_name="simulations"
    )
    country = models.ForeignKey(
        to=Country, on_delete=models.RESTRICT, related_name="simulations"
    )
    timeline = models.ForeignKey(
        to=VirtualTimeline, on_delete=models.RESTRICT, related_name="simulations"
    )

    def clean(self) -> None:
        """Validate that the country and timeline match the owning user settings.

        :raises ValidationError: If ``country`` or ``timeline`` belongs to a
            different ``UserSettings`` instance.
        """
        super().clean()
        if self.user_settings_id is None:
            return
        if errors := self._context_errors():
            raise ValidationError(errors)

    def _context_errors(self) -> dict[str, str]:
        errors: dict[str, str] = {}
        if (
            self.country_id is not None
            and self.country.user_settings_id != self.user_settings_id
        ):
            errors["country"] = "The country must belong to the user settings."
        if (
            self.timeline_id is not None
            and self.timeline.user_settings_id != self.user_settings_id
        ):
            errors["timeline"] = "The timeline must belong to the user settings."
        return errors

    class Meta:
        """Database constraints for simulation parameters."""

        constraints = [
            models.CheckConstraint(
                name="ck_simulation_office_retention_sensitivity",
                condition=models.Q(
                    office_retention_sensitivity__gte=_MIN_RETENTION_SENSITIVITY
                ),
            ),
            models.CheckConstraint(
                name="ck_simulation_social_influence_susceptibility",
                condition=models.Q(
                    social_influence_susceptibility__gte=_MIN_SUSCEPTIBILITY
                )
                & models.Q(social_influence_susceptibility__lte=_MAX_SUSCEPTIBILITY),
            ),
            models.CheckConstraint(
                name="ck_simulation_step_count_positive",
                condition=models.Q(step_count__isnull=True)
                | models.Q(step_count__gte=_MIN_STEP_COUNT),
            ),
        ]
