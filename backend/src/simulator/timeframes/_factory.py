from django.conf import settings
from django.utils.module_loading import import_string

from common.models import TimeFrameModel, TimeFrameSubject
from common.models.timeline import TimeFrameQuerySet, TimeFrameSubjectQuerySet

from ._base import TimeFrameLookup
from ._subject import TimeFrameSubjectLookup


def get_time_frame_lookup[T: TimeFrameModel](
    timeline_id: int, frames: TimeFrameQuerySet
) -> TimeFrameLookup[T]:
    """Instantiate the configured time frame lookup strategy.

    Resolve the dotted class path from ``settings.TIME_FRAME_LOOKUP_STRATEGY``
    enabling a strategy change without modifying callers. Call sites build a
    new lookup per candidate queryset.

    :param timeline_id: ``VirtualTimeline`` primary key.
    :param frames: Candidate time frames for the call site, evaluated lazily.
    :returns: A lookup conforming to ``TimeFrameLookup``.
    """
    strategy = import_string(settings.TIME_FRAME_LOOKUP_STRATEGY)
    return strategy(timeline_id, frames)


def get_subject_lookup[S: TimeFrameSubject](
    timeline_id: int, subjects: TimeFrameSubjectQuerySet
) -> TimeFrameSubjectLookup[S]:
    """Instantiate the configured time frame subject lookup strategy.

    Resolve the dotted class path from
    ``settings.TIME_FRAME_SUBJECT_LOOKUP_STRATEGY`` enabling a strategy change
    without modifying callers.

    :param timeline_id: ``VirtualTimeline`` primary key.
    :param subjects: Candidate subjects for the call site, evaluated lazily.
    :returns: A lookup conforming to ``TimeFrameSubjectLookup``.
    """
    strategy = import_string(settings.TIME_FRAME_SUBJECT_LOOKUP_STRATEGY)
    return strategy(timeline_id, subjects)
