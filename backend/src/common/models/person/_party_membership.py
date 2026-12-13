from django.db import models
from django.db.models import F, Q

from common.models import Party, PartyPosition, PartyPositionType
from common.models.timeline import (
    TimeFrameModel,
    TimeFrameSubject,
    TimeFrameSubjectQuerySet,
    TimelineMap,
    VirtualTimeline,
)

from ._person_relation import PersonRelationModel


class PartyMembershipQuerySet(TimeFrameSubjectQuerySet):
    def covers_leadership_stint(
        self,
        person,
        party: Party,
        timelines: list[VirtualTimeline],
        valid_from=None,
        valid_to=None,
    ) -> bool:
        """Check whether membership covers the entire leadership stint
        on all requested timelines.
        """
        periods = PartyMembershipPeriod.objects.filter(
            subject__in=self.filter(person=person),
            party=party,
        )

        if valid_from is None:
            periods = periods.filter(valid_from__isnull=True)
        else:
            periods = periods.filter(
                Q(valid_from__isnull=True) | Q(valid_from__lte=valid_from)
            )

        if valid_to is None:
            periods = periods.filter(valid_to__isnull=True)
        else:
            periods = periods.filter(
                Q(valid_to__isnull=True) | Q(valid_to__gte=valid_to)
            )

        if not timelines:
            return periods.filter(timelines__isnull=True).exists()

        return all(
            periods.filter(Q(timelines=timeline) | Q(timelines__isnull=True)).exists()
            for timeline in timelines
        )

    def related_positions(
        self,
        parties: models.QuerySet[Party] | None = None,
        timeline: VirtualTimeline | int | None = None,
    ) -> models.QuerySet[PartyPosition]:
        """The positions of the memberships' parties that apply to ``timeline``.

        A position is included when a membership period and the position's
        frames share a timeline. Frames without timeline links apply to all
        timelines. Without a timeline, every shared timeline is considered.
        """
        membership_on_all_timelines = Q(party__party_members__timelines__isnull=True)
        position_on_all_timelines = Q(time_frames__timelines__isnull=True)

        if timeline is None:
            all_matching_member_pos_timelines = Q(
                time_frames__timelines=F("party__party_members__timelines")
            )
            applies = (
                membership_on_all_timelines
                | position_on_all_timelines
                | all_matching_member_pos_timelines
            )
        else:
            member_pos_matching_timelines = Q(party__party_members__timelines=timeline)
            pos_matches_input_timeline = Q(time_frames__timelines=timeline)
            applies = (member_pos_matching_timelines | membership_on_all_timelines) & (
                pos_matches_input_timeline | position_on_all_timelines
            )

        scope = Q(party__party_members__subject__in=self)
        if parties is not None:
            scope &= Q(party__in=parties)

        return PartyPosition.objects.filter(scope & applies).distinct()


class PartyMembership(PersonRelationModel, TimeFrameSubject):
    person_related_name = "party_membership"
    sibling_fields = ("person",)
    objects = PartyMembershipQuerySet.as_manager()

    def time_frame_label(self) -> str:
        return f"{self.person.name}'s membership"

    @property
    def time_frames(self) -> models.Manager:
        return self.periods

    def sibling_time_frames(self) -> models.QuerySet:
        return PartyMembershipPeriod.objects.filter(subject__in=self.siblings())

    def most_recent_positions(
        self, timeline: VirtualTimeline | int | None = None
    ) -> TimelineMap[PartyPositionType]:
        """Fetch the most recent positions of the current party member.

        If a timeline is passed then the results are restricted to that timeline.
        If there are no positions, an empty dict is returned.
        """
        memberships = type(self).objects.filter(pk=self.pk)
        positions = memberships.related_positions(timeline=timeline)
        qs = positions.most_recent(timeline, per=(), per_timeline=True)
        return TimelineMap(
            (timeline_id, PartyPositionType(position))
            for timeline_id, position in qs.values_list(
                "time_frames__timelines", "position"
            )
        )


class PartyMembershipPeriod(TimeFrameModel):
    subject = models.ForeignKey(
        PartyMembership, on_delete=models.CASCADE, related_name="periods"
    )
    party = models.ForeignKey(
        "Party", on_delete=models.CASCADE, related_name="party_members"
    )

    def _conflicts_with_own_frame(self, other: TimeFrameModel) -> bool:
        return self.overlaps(other)
