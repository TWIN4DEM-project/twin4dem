from collections.abc import Iterable
from datetime import datetime

from django.db import models, transaction
from django.db.models import Q

from ._subject import TimeFrameSubject
from ._timeline import VirtualTimeline


class TimeFrameQuerySet(models.QuerySet):
    def of(self, subject: TimeFrameSubject) -> "TimeFrameQuerySet":
        if not isinstance(subject, TimeFrameSubject):
            raise TypeError(f"{type(subject).__name__} cannot occupy a time frame")
        if subject.pk is None:
            return self.none()
        return self.filter(subject=subject)

    def create_for(self, subject: TimeFrameSubject, **kwargs) -> models.Model:
        """Create a time frame for the subject, without validation."""
        if not isinstance(subject, TimeFrameSubject):
            raise TypeError(f"{type(subject).__name__} cannot occupy a time frame")
        return self.create(subject=subject, **kwargs)

    def covering(self, at: datetime) -> "TimeFrameQuerySet":
        """The frames whose interval contains ``at``."""
        return self.filter(
            Q(valid_from__isnull=True) | Q(valid_from__lte=at),
            Q(valid_to__isnull=True) | Q(valid_to__gt=at),
        )

    def covering_interval(
            self,
            valid_from: datetime | None = None,
            valid_to: datetime | None = None,
    ) -> "TimeFrameQuerySet":
        """The frames that contain the entire requested interval."""
        qs = (
            self.filter(valid_from__isnull=True)
            if valid_from is None
            else self.filter(
                Q(valid_from__isnull=True)
                | Q(valid_from__lte=valid_from)
            )
        )

        return (
            qs.filter(valid_to__isnull=True)
            if valid_to is None
            else qs.filter(
                Q(valid_to__isnull=True)
                | Q(valid_to__gte=valid_to)
            )
        )

    def covers(
            self,
            valid_from: datetime | None = None,
            valid_to: datetime | None = None,
            timelines: Iterable[VirtualTimeline | int] = (),
    ) -> bool:
        """Check continuous interval coverage on all requested timelines."""
        timelines = list(timelines)

        if not timelines:
            return self.filter(
                timelines__isnull=True
            )._covers_interval(valid_from, valid_to)

        return all(
            self.on_timeline(timeline)._covers_interval(valid_from, valid_to)
            for timeline in timelines
        )

    def _covers_interval(
            self,
            valid_from: datetime | None,
            valid_to: datetime | None,
    ) -> bool:
        """Check whether consecutive or overlapping frames cover an interval."""
        periods = self.order_by(
            models.F("valid_from").asc(nulls_first=True)
        ).values_list("valid_from", "valid_to")

        covered_until = valid_from

        for start, end in periods:
            if covered_until is None:
                if start is not None:
                    return False
            elif start is not None and start > covered_until:
                return False

            if end is None:
                return True

            if covered_until is None or end > covered_until:
                covered_until = end

            if valid_to is not None and covered_until >= valid_to:
                return True

        return False

    def on_timeline(self, timeline: VirtualTimeline | int) -> "TimeFrameQuerySet":
        """The frames that apply to the timeline (linked or unrestricted)."""
        return self.filter(Q(timelines=timeline) | Q(timelines__isnull=True)).distinct()

    def active_on(self, timeline: VirtualTimeline, at: datetime) -> "TimeFrameQuerySet":
        """The frames that apply to the timeline and contain ``at``."""
        return self.on_timeline(timeline).covering(at)

    def occupy(
        self,
        subject: TimeFrameSubject,
        valid_from: datetime | None = None,
        valid_to: datetime | None = None,
        timelines: Iterable[VirtualTimeline] = (),
        **model_kwargs,
    ) -> models.Model:
        """
        Validate and create a time frame for the subject, restricted to the given
        timelines (no timelines: all timelines).
        """
        if not isinstance(subject, TimeFrameSubject):
            raise TypeError(f"{type(subject).__name__} cannot occupy a time frame")
        timelines = list(timelines)
        frame = self.model(
            subject=subject,
            valid_from=valid_from,
            valid_to=valid_to,
            **model_kwargs,
        )
        frame.pending_timelines = timelines or None
        with transaction.atomic():
            frame.full_clean()
            frame.save()
            frame.timelines.set(timelines)
        return frame
