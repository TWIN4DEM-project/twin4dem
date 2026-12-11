import pytest
from django.test import override_settings

from simulator.timeframes import (
    MostRecentPastTimeFrameLookup,
    TimeFrameLookup,
    get_time_frame_lookup,
)
from tests.common.models.timeline.stub_app.models import StubSubject, StubTimeFrame


pytestmark = pytest.mark.django_db


class _StubTimeFrameLookup(TimeFrameLookup):
    def __call__(self, at):
        return None


@pytest.fixture
def subject(default_country) -> StubSubject:
    return StubSubject.objects.create(
        country=default_country, group="group", label="stub"
    )


@pytest.fixture
def new_time_frame(subject, dt):
    def _(valid_from=None, valid_to=None, timelines=()) -> StubTimeFrame:
        frame = StubTimeFrame.objects.create_for(
            subject,
            valid_from=dt(*valid_from) if valid_from else None,
            valid_to=dt(*valid_to) if valid_to else None,
        )
        frame.timelines.set(timelines)
        return frame

    return _


@pytest.fixture
def lookup(default_timeline) -> MostRecentPastTimeFrameLookup:
    return MostRecentPastTimeFrameLookup(
        default_timeline.pk, StubTimeFrame.objects.all()
    )


def test_lookup_returns_none_when_there_are_no_frames(lookup, dt):
    assert lookup(dt(2021)) is None


def test_lookup_returns_active_frame(lookup, new_time_frame, dt):
    active = new_time_frame((2020,), (2022,))

    assert lookup(dt(2021)) == active


def test_lookup_returns_open_ended_frame(lookup, new_time_frame, dt):
    open_ended = new_time_frame()

    assert lookup(dt(2021)) == open_ended


def test_lookup_returns_latest_elapsed_frame_when_none_is_active(
    lookup, new_time_frame, dt
):
    new_time_frame((2010,), (2012,))
    latest = new_time_frame((2013,), (2015,))

    assert lookup(dt(2021)) == latest


def test_lookup_prefers_active_frame_over_elapsed_frame(lookup, new_time_frame, dt):
    new_time_frame((2010,), (2012,))
    active = new_time_frame((2020,), (2022,))

    assert lookup(dt(2021)) == active


def test_lookup_ignores_frames_that_start_after_the_timestamp(
    lookup, new_time_frame, dt
):
    new_time_frame((2030,), (2031,))

    assert lookup(dt(2021)) is None


@pytest.mark.parametrize(
    "at,expected",
    [((2020,), True), ((2019, 12, 31), False)],
    ids=["frame starts at the timestamp", "frame starts the day after"],
)
def test_lookup_start_bound_is_inclusive(lookup, new_time_frame, dt, at, expected):
    frame = new_time_frame((2020,), (2022,))

    assert (lookup(dt(*at)) == frame) is expected


def test_lookup_treats_frame_ending_at_timestamp_as_elapsed(lookup, new_time_frame, dt):
    ending = new_time_frame((2010,), (2020,))
    new_time_frame((2021,), (2022,))

    assert lookup(dt(2020)) == ending


def test_lookup_breaks_ties_with_the_highest_primary_key(lookup, new_time_frame, dt):
    new_time_frame((2020,), (2022,))
    newest = new_time_frame((2020,), (2022,))

    assert lookup(dt(2021)) == newest


def test_lookup_includes_frames_linked_to_the_timeline(
    lookup, new_time_frame, default_timeline, dt
):
    linked = new_time_frame((2020,), (2022,), [default_timeline])

    assert lookup(dt(2021)) == linked


def test_lookup_excludes_frames_linked_to_another_timeline(
    lookup, new_time_frame, alternate_timeline, dt
):
    new_time_frame((2020,), (2022,), [alternate_timeline])

    assert lookup(dt(2021)) is None


def test_lookup_returns_frame_with_subject_and_timelines_prefetched(
    lookup, new_time_frame, default_timeline, dt, django_assert_num_queries
):
    new_time_frame((2020,), (2022,), [default_timeline])
    frame = lookup(dt(2021))

    with django_assert_num_queries(0):
        assert frame.subject.label == "stub"
        assert frame.timeline_ids == {default_timeline.pk}


def test_lookup_is_lazy_until_called(default_timeline, django_assert_num_queries):
    with django_assert_num_queries(0):
        MostRecentPastTimeFrameLookup(default_timeline.pk, StubTimeFrame.objects.all())


def test_time_frame_lookup_is_abstract(default_timeline):
    with pytest.raises(TypeError):
        TimeFrameLookup(default_timeline.pk, StubTimeFrame.objects.all())


def test_factory_returns_most_recent_past_lookup_by_default(default_timeline):
    result = get_time_frame_lookup(default_timeline.pk, StubTimeFrame.objects.all())

    assert isinstance(result, MostRecentPastTimeFrameLookup)


@override_settings(TIME_FRAME_LOOKUP_STRATEGY=f"{__name__}._StubTimeFrameLookup")
def test_factory_instantiates_the_configured_strategy(default_timeline):
    result = get_time_frame_lookup(default_timeline.pk, StubTimeFrame.objects.all())

    assert isinstance(result, _StubTimeFrameLookup)
