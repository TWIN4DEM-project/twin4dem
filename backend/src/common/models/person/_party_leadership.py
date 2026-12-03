from django.db import models

from common.models.timeline import TimeFrameSubject, TimeFrameModel


class PartyLeadership(TimeFrameSubject):
    person = models.ForeignKey(
        "Person", on_delete=models.CASCADE, null=False, related_name="party_leadership"
    )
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
