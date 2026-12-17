from typing import TYPE_CHECKING
from django.db import models

from ..timeline import TimeFrameSubject, TimeFrameModel
from ._person_relation import PersonRelationModel

if TYPE_CHECKING:
    from ._person import Person


class OfficeHolding(PersonRelationModel, TimeFrameSubject):
    person_related_name = "institutional_career"
    sibling_fields = ("person",)

    def time_frame_label(self) -> str:
        return f"{self.person.name}"

    def time_frames(self) -> models.Manager:
        return self.spans

    def sibling_time_frames(self) -> models.QuerySet:
        return OfficeSpan.objects.filter(subject__in=self.siblings())


class OfficeSpan(TimeFrameModel):
    UNSPECIFIED_ROLE = "<unspecified>"
    subject = models.ForeignKey(
        OfficeHolding, on_delete=models.CASCADE, null=False, related_name="spans"
    )
    institution = models.ForeignKey(
        "Institution",
        on_delete=models.CASCADE,
        null=False,
        related_name="office_holders",
    )
    role = models.CharField(max_length=120, null=True, blank=True, default=None)
    is_head = models.BooleanField(null=False, blank=False, default=False)
    can_vote = models.BooleanField(null=False, blank=False, default=True)
    is_full_member = models.BooleanField(null=False, blank=False, default=True)

    @property
    def person(self) -> "Person":
        return self.subject.person

    def __str__(self):
        base = super().__str__()
        role = self.role or self.UNSPECIFIED_ROLE
        head = "*" if self.is_head else ""
        return f"{head}{role} {base}"

    def _conflicts_with_own_frame(self, other: TimeFrameModel) -> bool:
        # a person may hold several offices at the same time
        return False
