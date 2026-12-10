from datetime import datetime

from django.db.models import F, Q

from common.models import TimeFrameModel

from ._base import TimeFrameLookup

_MOST_RECENT_FIRST = (
    F("valid_to").desc(nulls_first=True),
    F("valid_from").desc(nulls_last=True),
    "-pk",
)


class MostRecentPastTimeFrameLookup[T: TimeFrameModel](TimeFrameLookup[T]):
    """Resolve the most recent frame that started at or before the timestamp.

    This rule accepts active and elapsed time frames. A frame is active
    when ``valid_to`` is either empty or after the timestamp. Falling back to an
    elapsed frame keeps agents resolvable across gaps in the temporal data,
    such as the weeks between two governments.

    .. note::
        Frames that start after the timestamp are not valid candidates. Valid
        time frames are sorted by ``valid_to`` descending with open-ended frames
        first, so active time frames precede elapsed ones. The elapsed time
        frame that ended last wins if the query set contains only elapsed time
        frames. Ties break on ``valid_from`` descending (an empty start sorts
        last), then on primary key descending, which makes the result
        deterministic.
    """

    def __call__(self, at: datetime) -> T | None:
        """Return the most recent time frame that started at or before ``at``.

        :param at: Timezone-aware timestamp.
        :returns: The most recent past frame, or ``None`` if every candidate
            starts after ``at`` or there are no candidates.
        """
        started = Q(valid_from__isnull=True) | Q(valid_from__lte=at)
        return self._frames.filter(started).order_by(*_MOST_RECENT_FIRST).first()
