"""Persistent simulation step model driving per-step execution."""

from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Max

from ._simulation import Simulation

_FIRST_STEP_NO = 1


class SimulationStep(models.Model):
    """Record a single persistent step and its evaluation timestamp.

    Each step binds a 1-based ``step_no`` within a :class:`Simulation` to the
    exact ``simulation_timestamp`` used by temporal resolvers and adapters to
    infer institutions, offices, and party positions.

    .. note::
        When ``step_no`` is omitted on save, :meth:`save` acquires a row lock
        on the parent :class:`Simulation` inside an atomic transaction and
        assigns ``max(step_no) + 1`` (starting at ``1``) before running full
        model validation.
    """

    id = models.BigAutoField(primary_key=True)
    simulation = models.ForeignKey(
        to=Simulation, on_delete=models.CASCADE, related_name="steps"
    )
    step_no = models.PositiveBigIntegerField(
        blank=True, validators=[MinValueValidator(_FIRST_STEP_NO)]
    )
    simulation_timestamp = models.DateTimeField(null=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        """Format the simulation and step number for display.

        :returns: Human-readable identifier for the simulation step.
        """
        return f"SimulationStep(simulation={self.simulation_id}, step={self.step_no})"

    def save(self, *args, **kwargs) -> None:
        """Assign an auto-incremented step number if omitted, validate, and save.

        :raises ValidationError: If ``step_no`` is less than ``1``, duplicates
            an existing step on the same simulation, or required fields are
            missing.
        """
        with transaction.atomic():
            if self.step_no is None and self.simulation_id is not None:
                self.step_no = self._next_step_no()
            self.full_clean()
            super().save(*args, **kwargs)

    def _next_step_no(self) -> int:
        Simulation.objects.select_for_update().filter(pk=self.simulation_id).exists()
        last_step = SimulationStep.objects.filter(
            simulation_id=self.simulation_id
        ).aggregate(max_step=Max("step_no"))["max_step"]
        return _FIRST_STEP_NO if last_step is None else last_step + 1

    class Meta:
        """Database table name and uniqueness/range constraints."""

        db_table = "simulation_step"
        constraints = [
            models.UniqueConstraint(
                name="uq_simulation_step_simulation_step_no",
                fields=["simulation", "step_no"],
            ),
            models.CheckConstraint(
                name="ck_simulation_step_step_no_positive",
                condition=models.Q(step_no__gte=_FIRST_STEP_NO),
            ),
        ]
