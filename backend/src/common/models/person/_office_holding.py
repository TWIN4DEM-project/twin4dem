from typing import TYPE_CHECKING
from django.db import models

from ..timeline import TimeFrameSubject, TimeFrameModel

if TYPE_CHECKING:
    from ._person import Person


class OfficeHolding(TimeFrameSubject):
    person = models.ForeignKey(
        "Person", on_delete=models.CASCADE, null=False, related_name="offices"
    )
    institution = models.ForeignKey(
        "Institution",
        on_delete=models.CASCADE,
        null=False,
        related_name="office_holders",
    )
    sibling_fields = ("person",)

    def time_frame_label(self) -> str:
        return f"{self.person.name} ({self.institution.label})"

    def time_frames(self) -> models.Manager:
        return self.spans

    def sibling_time_frames(self) -> models.QuerySet:
        return OfficeSpan.objects.filter(subject__in=self.siblings())


class OfficeSpan(TimeFrameModel):
    subject = models.ForeignKey(
        OfficeHolding, on_delete=models.CASCADE, null=False, related_name="spans"
    )
    role = models.CharField(max_length=50, null=True, blank=True, default=None)
    is_head = models.BooleanField(null=False, blank=False, default=False)

    @property
    def person(self) -> "Person":
        return self.subject.person
