from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from ..timeline import VirtualTimeline
from ..world import (
    Country,
    UserSettings,
)


class Simulation(models.Model):
    """A simulation of a country on a virtual timeline, at a point in time."""

    class Status(models.TextChoices):
        NEW = "new"
        RUNNING = "running"
        COMPLETE = "complete"
        ERROR = "error"

    id = models.AutoField(primary_key=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status = models.CharField(choices=Status.choices, default=Status.NEW)
    current_step = models.PositiveBigIntegerField(default=0)
    office_retention_sensitivity = models.FloatField(default=5.0)
    social_influence_susceptibility = models.FloatField(default=0.5)

    user_settings = models.ForeignKey(
        to=UserSettings, on_delete=models.CASCADE, related_name="simulations"
    )
    # where and when the simulation takes place; a country or timeline that was
    # simulated cannot be deleted on its own
    country = models.ForeignKey(
        to=Country, on_delete=models.RESTRICT, related_name="simulations"
    )
    timeline = models.ForeignKey(
        to=VirtualTimeline, on_delete=models.RESTRICT, related_name="simulations"
    )
    valid_at = models.DateTimeField(default=timezone.now)

    def clean(self):
        super().clean()
        errors = {}
        if self.user_settings_id is not None:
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
        if errors:
            raise ValidationError(errors)

    class Meta:
        constraints = [
            models.CheckConstraint(
                name="ck_simulation_office_retention_sensitivity",
                condition=models.Q(office_retention_sensitivity__gte=5.0),
            ),
            models.CheckConstraint(
                name="ck_simulation_social_influence_susceptibility",
                condition=models.Q(social_influence_susceptibility__gte=0.0)
                & models.Q(social_influence_susceptibility__lte=1.0),
            ),
        ]
