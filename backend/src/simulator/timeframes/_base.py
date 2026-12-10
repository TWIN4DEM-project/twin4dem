from abc import ABC, abstractmethod
from datetime import datetime

from common.models import TimeFrameModel
from common.models.timeline import TimeFrameQuerySet


class TimeFrameLookup[T: TimeFrameModel](ABC):
    """Define the callable interface for resolving a time frame at a timestamp.

    Subclasses decide how to find the time frames corresponding to a timestamp.
    Separating this decision from the callers allows swapping the time frame
    resolution rule during research design without touching the submodels or
    the adapters.

    The candidate time frames are restricted to the given timeline and their
    ``subject`` and ``timelines`` are always preloaded, allowing callers to read
    both from the returned object without further queries.

    :param timeline_id: ``VirtualTimeline`` primary key. Only time frames linked
        to this timeline are considered. Time frames without timeline links
        apply to every timeline, including the present timeline.
    :param frames: Queryset scoped by the call site (e.g. office spans, party
        membership periods, party leadership stints, institutions).
    """

    def __init__(self, timeline_id: int, frames: TimeFrameQuerySet) -> None:
        self._timeline_id = timeline_id
        self._frames = (
            frames.on_timeline(timeline_id)
            .select_related("subject")
            .prefetch_related("timelines")
        )

    @abstractmethod
    def __call__(self, at: datetime) -> T | None:
        """Resolve the time frame corresponding to the timestamp.

        :param at: a timezone-aware timestamp.
        :returns: The resolved time frame, or ``None`` when the database does
            not contain a valid time frame corresponding to the given timestamp.
            Missing temporal data is an expected case which must be handled by
            the caller.
        """
