from abc import ABC, abstractmethod
from datetime import datetime

from django.db.models import Exists, F, OuterRef, Prefetch, Q, Subquery

from common.models import TimeFrameModel, TimeFrameSubject
from common.models.timeline import TimeFrameQuerySet, TimeFrameSubjectQuerySet

from ._most_recent_past import MOST_RECENT_FIRST, MostRecentPastTimeFrameLookup

_SUBJECT_MOST_RECENT_FIRST = (
    F("best_valid_to").desc(nulls_first=True),
    F("best_valid_from").desc(nulls_last=True),
    "-pk",
)


class TimeFrameSubjectLookup[S: TimeFrameSubject](ABC):
    """Define the callable interface for resolving time-framed subjects.

    Implementations filter a subject queryset to subjects valid on the given
    timeline at a timestamp (including frameless subjects that apply at all
    times on all timelines) and preload matching frames and their timelines.

    :param timeline_id: ``VirtualTimeline`` primary key.
    :param subjects: Candidate ``TimeFrameSubjectQuerySet`` scoped by the
        caller.
    """

    def __init__(self, timeline_id: int, subjects: TimeFrameSubjectQuerySet) -> None:
        self._timeline_id = timeline_id
        self._subjects = subjects

    @classmethod
    def _time_frame_relation(
        cls,
        model: type[TimeFrameSubject],
    ) -> tuple[str, type[TimeFrameModel]]:
        for rel in model._meta.related_objects:
            if (
                rel.field.name == "subject"
                and rel.related_model is not None
                and issubclass(rel.related_model, TimeFrameModel)
            ):
                return rel.get_accessor_name(), rel.related_model
        raise TypeError(f"{model.__name__} has no TimeFrameModel reverse relation")

    @abstractmethod
    def __call__(self, at: datetime) -> TimeFrameSubjectQuerySet:
        """Resolve subjects valid on the configured timeline at ``at``.

        :param at: Timezone-aware timestamp.
        :returns: A ``TimeFrameSubjectQuerySet`` with valid time frames and
            their timelines prefetched.
        """


class MostRecentPastSubjectLookup[S: TimeFrameSubject](TimeFrameSubjectLookup[S]):
    """Resolve subjects using active or most-recent-past frames at ``at``.

    Frameless subjects (having no time frames at all) are always included and
    ordered ahead of elapsed subjects because they are active at all times on
    all timelines.
    """

    def __call__(self, at: datetime) -> TimeFrameSubjectQuerySet:
        """Return matching subjects ordered from most recent to oldest.

        :param at: Timezone-aware timestamp.
        :returns: ``TimeFrameSubjectQuerySet`` with valid frames and their
            timelines prefetched.
        """
        relation, frame_model = self._time_frame_relation(self._subjects.model)
        candidates = self._candidate_frames(frame_model, at)
        matching_frames = MostRecentPastTimeFrameLookup(
            self._timeline_id, frame_model.objects.all()
        )(at)
        has_any = Exists(frame_model.objects.filter(subject_id=OuterRef("pk")))
        return (
            self._subjects.filter(~has_any | Exists(candidates))
            .annotate(
                best_valid_to=Subquery(candidates.values("valid_to")[:1]),
                best_valid_from=Subquery(candidates.values("valid_from")[:1]),
            )
            .order_by(*_SUBJECT_MOST_RECENT_FIRST)
            .prefetch_related(Prefetch(relation, queryset=matching_frames))
        )

    def _candidate_frames(
        self, frame_model: type[TimeFrameModel], at: datetime
    ) -> TimeFrameQuerySet:
        on_timeline = Q(timelines=self._timeline_id) | Q(timelines__isnull=True)
        started = Q(valid_from__isnull=True) | Q(valid_from__lte=at)
        return (
            frame_model.objects.filter(subject_id=OuterRef("pk"))
            .filter(on_timeline)
            .filter(started)
            .order_by(*MOST_RECENT_FIRST)
        )
