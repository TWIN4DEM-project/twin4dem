
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models

from common.models.timeline import TimeFrameModel, TimeFrameSubject

from ._person_relation import PersonRelationModel


class PartyLeadership(PersonRelationModel, TimeFrameSubject):
    person_related_name = "party_leadership"
    sibling_fields = ("person",)

    def time_frame_label(self) -> str:
        return f"'{self.person.name}' leader"

    @property
    def time_frames(self) -> models.Manager:
        return self.stints

    def sibling_time_frames(self) -> models.QuerySet:
        return PartyLeadershipStint.objects.filter(subject__in=self.siblings())


class PartyLeadershipStint(TimeFrameModel):
    subject = models.ForeignKey(
        "PartyLeadership", on_delete=models.CASCADE, null=False, related_name="stints"
    )
    party = models.ForeignKey(
        "Party", on_delete=models.CASCADE, null=False, related_name="leader_stints"
    )

    def _conflicts_with_own_frame(self, other: TimeFrameModel) -> bool:
        return self.overlaps(other)

    def clean(self) -> None:
        """Ensure membership coverage throughout the leadership stint."""
        super().clean()

        if self.subject_id is None or self.party_id is None:
            return

        try:
            person = self.subject.person
        except ObjectDoesNotExist:
            return

        if not person.membership_periods.filter(party_id=self.party_id).covers(
            self.valid_from,
            self.valid_to,
            self._get_own_timelines() or (),
        ):
            raise ValidationError(
                "The person must be a valid member of the party "
                "on all applicable timelines throughout the "
                "entire leadership stint."
            )
