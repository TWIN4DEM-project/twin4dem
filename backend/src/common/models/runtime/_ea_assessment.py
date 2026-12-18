"""Persistent executive aggrandisement assessment model linked to steps."""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from ._step import SimulationStep

_MIN_NORM_SCORE = 0.0
_MAX_NORM_SCORE = 1.0
_SOURCE_ID_MAX_LENGTH = 255
_SHORT_TEXT_MAX_LENGTH = 100


class ExecutiveAggrandisementAssessment(models.Model):
    """Store a legal document's executive aggrandisement assessment for a step.

    Links one-to-one with :class:`SimulationStep` so imported assessments drive
    step timestamps while allowing regular simulations to create steps without
    associated assessments.
    """

    id = models.BigAutoField(primary_key=True)
    step = models.OneToOneField(
        to=SimulationStep,
        on_delete=models.CASCADE,
        related_name="ea_assessment",
    )
    source_id = models.CharField(max_length=_SOURCE_ID_MAX_LENGTH)
    title = models.TextField()
    publication_date = models.DateField(null=False)
    act_type = models.CharField(max_length=_SHORT_TEXT_MAX_LENGTH)
    norm_score = models.FloatField(
        validators=[
            MinValueValidator(_MIN_NORM_SCORE),
            MaxValueValidator(_MAX_NORM_SCORE),
        ]
    )
    source_system = models.CharField(max_length=_SHORT_TEXT_MAX_LENGTH)
    record_updated_at = models.DateTimeField(null=False)

    def __str__(self) -> str:
        """Format the assessment identifier and linked step for display.

        :returns: Human-readable representation of the assessment record.
        """
        return (
            f"ExecutiveAggrandisementAssessment("
            f"source_id={self.source_id}, step={self.step_id})"
        )

    def save(self, *args, **kwargs) -> None:
        """Validate model fields and constraints before persisting.

        :raises ValidationError: If field validation or uniqueness fails.
        """
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        """Database table name and score range constraints."""

        db_table = "executive_aggrandisement_assessment"
        constraints = [
            models.CheckConstraint(
                name="ck_ea_assessment_norm_score_range",
                condition=models.Q(norm_score__gte=_MIN_NORM_SCORE)
                & models.Q(norm_score__lte=_MAX_NORM_SCORE),
            ),
        ]
