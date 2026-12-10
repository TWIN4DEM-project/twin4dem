import pytest
from django.test import override_settings

from common.models import Country, Institution, OfficeHolding, OfficeSpan, Person
from common.models.timeline import TimeFrameQuerySet, TimeFrameSubjectQuerySet
from simulator.timeframes import (
    MostRecentPastSubjectLookup,
    MostRecentPastTimeFrameLookup,
    TimeFrameLookup,
    TimeFrameSubjectLookup,
    get_subject_lookup,
    get_time_frame_lookup,
)
from tests.common.models.timeline.stub_app.models import StubSubject, StubTimeFrame


pytestmark = pytest.mark.django_db


class _StubTimeFrameLookup(TimeFrameLookup):
    def __call__(self, at):
        return self._frames.none()


class _StubSubjectLookup(TimeFrameSubjectLookup):
    def __call__(self, at):
        return self._subjects.none()


@pytest.fixture
def subject(default_country) -> StubSubject:
    return StubSubject.objects.create(
        country=default_country, group="group", label="stub"
    )


@pytest.fixture
def new_subject(default_country):
    def _(label: str, group: str = "group") -> StubSubject:
        return StubSubject.objects.create(
            country=default_country, group=group, label=label
        )

    return _


@pytest.fixture
def new_time_frame_for(dt):
    def _(
        target: StubSubject, valid_from=None, valid_to=None, timelines=()
    ) -> StubTimeFrame:
        frame = StubTimeFrame.objects.create_for(
            target,
            valid_from=dt(*valid_from) if valid_from else None,
            valid_to=dt(*valid_to) if valid_to else None,
        )
        frame.timelines.set(timelines)
        return frame

    return _


@pytest.fixture
def new_time_frame(subject, new_time_frame_for):
    def _(valid_from=None, valid_to=None, timelines=()) -> StubTimeFrame:
        return new_time_frame_for(subject, valid_from, valid_to, timelines)

    return _


@pytest.fixture
def lookup(default_timeline) -> MostRecentPastTimeFrameLookup:
    return MostRecentPastTimeFrameLookup(
        default_timeline.pk, StubTimeFrame.objects.all()
    )


@pytest.fixture
def subject_lookup(default_timeline) -> MostRecentPastSubjectLookup:
    return MostRecentPastSubjectLookup(default_timeline.pk, StubSubject.objects.all())


def test_lookup_returns_empty_queryset_when_there_are_no_frames(lookup, dt):
    result = lookup(dt(2021))

    assert isinstance(result, TimeFrameQuerySet)
    assert not result.exists()


def test_lookup_returns_active_frame(lookup, new_time_frame, dt):
    active = new_time_frame((2020,), (2022,))

    assert list(lookup(dt(2021))) == [active]


def test_lookup_returns_open_ended_frame(lookup, new_time_frame, dt):
    open_ended = new_time_frame()

    assert list(lookup(dt(2021))) == [open_ended]


def test_lookup_orders_elapsed_frames_by_most_recent_end(lookup, new_time_frame, dt):
    older = new_time_frame((2010,), (2012,))
    latest = new_time_frame((2013,), (2015,))

    assert list(lookup(dt(2021))) == [latest, older]


def test_lookup_prefers_active_frame_over_elapsed_frame(lookup, new_time_frame, dt):
    elapsed = new_time_frame((2010,), (2012,))
    active = new_time_frame((2020,), (2022,))

    assert list(lookup(dt(2021))) == [active, elapsed]


def test_lookup_ignores_frames_that_start_after_the_timestamp(
    lookup, new_time_frame, dt
):
    new_time_frame((2030,), (2031,))

    assert not lookup(dt(2021)).exists()


@pytest.mark.parametrize(
    "at,expected",
    [((2020,), True), ((2019, 12, 31), False)],
    ids=["frame starts at the timestamp", "frame starts the day after"],
)
def test_lookup_start_bound_is_inclusive(lookup, new_time_frame, dt, at, expected):
    frame = new_time_frame((2020,), (2022,))

    assert (lookup(dt(*at)).first() == frame) is expected


def test_lookup_treats_frame_ending_at_timestamp_as_elapsed(lookup, new_time_frame, dt):
    ending = new_time_frame((2010,), (2020,))
    new_time_frame((2021,), (2022,))

    assert list(lookup(dt(2020))) == [ending]


def test_lookup_breaks_ties_with_the_highest_primary_key(lookup, new_time_frame, dt):
    older = new_time_frame((2020,), (2022,))
    newest = new_time_frame((2020,), (2022,))

    assert list(lookup(dt(2021))) == [newest, older]


def test_lookup_includes_frames_linked_to_the_timeline(
    lookup, new_time_frame, default_timeline, dt
):
    linked = new_time_frame((2020,), (2022,), [default_timeline])

    assert list(lookup(dt(2021))) == [linked]


def test_lookup_excludes_frames_linked_to_another_timeline(
    lookup, new_time_frame, alternate_timeline, dt
):
    new_time_frame((2020,), (2022,), [alternate_timeline])

    assert not lookup(dt(2021)).exists()


def test_lookup_returns_frame_with_subject_and_timelines_prefetched(
    lookup, new_time_frame, default_timeline, dt, django_assert_num_queries
):
    new_time_frame((2020,), (2022,), [default_timeline])
    frame = lookup(dt(2021)).first()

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


def test_subject_lookup_returns_empty_queryset_when_no_subjects(subject_lookup, dt):
    result = subject_lookup(dt(2021))

    assert isinstance(result, TimeFrameSubjectQuerySet)
    assert not result.exists()


def test_subject_lookup_returns_frameless_subject(subject_lookup, new_subject, dt):
    frameless = new_subject("frameless")

    assert list(subject_lookup(dt(2021))) == [frameless]


def test_subject_lookup_returns_active_framed_subject(
    subject_lookup, new_subject, new_time_frame_for, dt
):
    active = new_subject("active")
    new_time_frame_for(active, (2020,), (2022,))

    assert list(subject_lookup(dt(2021))) == [active]


def test_subject_lookup_returns_open_ended_framed_subject(
    subject_lookup, new_subject, new_time_frame_for, dt
):
    open_ended = new_subject("open")
    new_time_frame_for(open_ended)

    assert list(subject_lookup(dt(2021))) == [open_ended]


def test_subject_lookup_prefers_active_subject_over_elapsed(
    subject_lookup, new_subject, new_time_frame_for, dt
):
    elapsed = new_subject("elapsed")
    new_time_frame_for(elapsed, (2010,), (2012,))
    active = new_subject("active")
    new_time_frame_for(active, (2020,), (2022,))

    assert list(subject_lookup(dt(2021))) == [active, elapsed]


def test_subject_lookup_orders_elapsed_subjects_by_latest_end(
    subject_lookup, new_subject, new_time_frame_for, dt
):
    older = new_subject("older")
    new_time_frame_for(older, (2010,), (2012,))
    recent = new_subject("recent")
    new_time_frame_for(recent, (2013,), (2015,))

    assert list(subject_lookup(dt(2021))) == [recent, older]


def test_subject_lookup_excludes_future_only_subject(
    subject_lookup, new_subject, new_time_frame_for, dt
):
    future = new_subject("future")
    new_time_frame_for(future, (2030,), (2031,))

    assert not subject_lookup(dt(2021)).exists()


def test_subject_lookup_ignores_future_frames_when_ordering(
    subject_lookup, new_subject, new_time_frame_for, dt
):
    with_future = new_subject("with_future")
    new_time_frame_for(with_future, (2010,), (2012,))
    new_time_frame_for(with_future, (2030,), (2031,))
    more_recent = new_subject("more_recent")
    new_time_frame_for(more_recent, (2013,), (2015,))

    assert list(subject_lookup(dt(2021))) == [more_recent, with_future]


def test_subject_lookup_excludes_subject_only_on_another_timeline(
    subject_lookup, new_subject, new_time_frame_for, alternate_timeline, dt
):
    other = new_subject("other")
    new_time_frame_for(other, (2020,), (2022,), [alternate_timeline])

    assert not subject_lookup(dt(2021)).exists()


def test_subject_lookup_includes_subject_linked_to_target_timeline(
    subject_lookup, new_subject, new_time_frame_for, default_timeline, dt
):
    linked = new_subject("linked")
    new_time_frame_for(linked, (2020,), (2022,), [default_timeline])

    assert list(subject_lookup(dt(2021))) == [linked]


def test_subject_lookup_preserves_initial_filter(
    default_timeline, new_subject, new_time_frame_for, dt
):
    wanted = new_subject("wanted", group="a")
    other = new_subject("other", group="b")
    lookup = MostRecentPastSubjectLookup(
        default_timeline.pk, StubSubject.objects.filter(group="a")
    )

    assert list(lookup(dt(2021))) == [wanted]
    assert other not in lookup(dt(2021))


def test_subject_lookup_prefetches_valid_time_frames_and_timelines(
    subject_lookup,
    new_subject,
    new_time_frame_for,
    default_timeline,
    alternate_timeline,
    dt,
    django_assert_num_queries,
):
    subj = new_subject("multi")
    valid = new_time_frame_for(subj, (2020,), (2022,), [default_timeline])
    new_time_frame_for(subj, (2020,), (2022,), [alternate_timeline])
    new_time_frame_for(subj, (2030,), (2031,), [default_timeline])

    results = list(subject_lookup(dt(2021)))

    assert results == [subj]
    with django_assert_num_queries(0):
        frames = list(results[0].time_frames.all())
        assert frames == [valid]
        assert frames[0].timeline_ids == {default_timeline.pk}


def test_subject_lookup_prefetches_empty_frames_for_frameless_subject(
    subject_lookup, new_subject, dt, django_assert_num_queries
):
    new_subject("frameless")

    results = list(subject_lookup(dt(2021)))

    with django_assert_num_queries(0):
        assert list(results[0].time_frames.all()) == []


def test_subject_lookup_supports_custom_frame_relation_name(
    default_country, default_timeline, dt, django_assert_num_queries
):
    institution = Institution.objects.get(pk=1)
    person = Person.objects.create(name="Ada", country=default_country)
    holding = OfficeHolding.objects.create(person=person)
    span = OfficeSpan.objects.create_for(
        holding, institution=institution, valid_from=dt(2020), valid_to=dt(2022)
    )
    span.timelines.set([default_timeline])
    lookup = MostRecentPastSubjectLookup(
        default_timeline.pk, OfficeHolding.objects.all()
    )

    results = list(lookup(dt(2021)))

    assert results == [holding]
    with django_assert_num_queries(0):
        assert list(results[0].spans.all()) == [span]


def test_subject_lookup_rejects_model_without_time_frame_relation(default_timeline, dt):
    lookup = MostRecentPastSubjectLookup(default_timeline.pk, Country.objects.all())

    with pytest.raises(TypeError):
        lookup(dt(2021))


def test_subject_lookup_is_lazy_until_called(
    default_timeline, django_assert_num_queries
):
    with django_assert_num_queries(0):
        MostRecentPastSubjectLookup(default_timeline.pk, StubSubject.objects.all())


def test_time_frame_subject_lookup_is_abstract(default_timeline):
    with pytest.raises(TypeError):
        TimeFrameSubjectLookup(default_timeline.pk, StubSubject.objects.all())


def test_subject_factory_returns_most_recent_past_lookup_by_default(default_timeline):
    result = get_subject_lookup(default_timeline.pk, StubSubject.objects.all())

    assert isinstance(result, MostRecentPastSubjectLookup)


@override_settings(TIME_FRAME_SUBJECT_LOOKUP_STRATEGY=f"{__name__}._StubSubjectLookup")
def test_subject_factory_instantiates_the_configured_strategy(default_timeline):
    result = get_subject_lookup(default_timeline.pk, StubSubject.objects.all())

    assert isinstance(result, _StubSubjectLookup)
