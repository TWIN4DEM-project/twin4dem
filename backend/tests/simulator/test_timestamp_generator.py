from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from itertools import islice
from types import SimpleNamespace

import pytest
from django.test import override_settings

from common.models import (
    ExecutiveAggrandisementAssessment,
    FixedDeltaGeneratorKwargs,
    Simulation,
    SimulationStep,
)
from simulator.timestamps import (
    EaAssessmentTimestampGenerator,
    FixedDeltaTimestampGenerator,
    StepTimestampGenerator,
    get_step_timestamp_generator,
)

ANCHOR_DATE = date(2024, 1, 15)
ANCHOR_TS = datetime.combine(ANCHOR_DATE, time.min, tzinfo=UTC)
ONE_DAY = timedelta(days=1)


class _StubTimestampGenerator(StepTimestampGenerator):
    def __init__(self, simulation: Simulation, start_step: int | None = None) -> None:
        super().__init__(simulation, start_step=start_step)
        self._offset = 0

    def __next__(self) -> datetime:
        base = datetime.combine(
            self._simulation.simulation_start_date, time.min, tzinfo=UTC
        )
        ts = base + timedelta(minutes=self._start_step + self._offset)
        self._offset += 1
        return ts


@pytest.fixture
def anchored_simulation(simulation):
    simulation.simulation_start_date = ANCHOR_DATE
    simulation.save(update_fields=["simulation_start_date"])
    return simulation


@pytest.fixture
def ea_assessment_factory(anchored_simulation):
    def _make(
        step_no: int, publication_date: date
    ) -> ExecutiveAggrandisementAssessment:
        step = SimulationStep.objects.create(
            simulation=anchored_simulation,
            step_no=step_no,
            simulation_timestamp=ANCHOR_TS,
        )
        return ExecutiveAggrandisementAssessment.objects.create(
            step=step,
            source_id=f"DOC-{step_no}",
            title=f"Act {step_no}",
            publication_date=publication_date,
            act_type="LOI",
            norm_score=0.5,
            source_system="wp3",
            record_updated_at=ANCHOR_TS,
        )

    return _make


def test_step_timestamp_generator_is_iterator(anchored_simulation):
    generator = FixedDeltaTimestampGenerator(anchored_simulation, time_delta=ONE_DAY)

    assert isinstance(generator, Iterator)
    assert iter(generator) is generator


def test_step_timestamp_generator_is_abstract(anchored_simulation):
    with pytest.raises(TypeError):
        StepTimestampGenerator(anchored_simulation)


def test_fixed_delta_generator_anchors_step_one_on_simulation_start_date(
    anchored_simulation,
):
    generator = FixedDeltaTimestampGenerator(
        anchored_simulation, start_step=1, time_delta=ONE_DAY
    )

    assert next(generator) == ANCHOR_TS


def test_fixed_delta_generator_defaults_start_step_to_next_current_step(
    anchored_simulation,
):
    anchored_simulation.current_step = 2
    anchored_simulation.save(update_fields=["current_step"])
    generator = FixedDeltaTimestampGenerator(anchored_simulation, time_delta=ONE_DAY)

    assert next(generator) == ANCHOR_TS + 2 * ONE_DAY


def test_fixed_delta_generator_yields_advancing_timestamps_across_next_calls(
    anchored_simulation,
):
    generator = FixedDeltaTimestampGenerator(
        anchored_simulation, start_step=1, time_delta=ONE_DAY
    )

    result = list(islice(generator, 3))

    assert result == [
        ANCHOR_TS,
        ANCHOR_TS + ONE_DAY,
        ANCHOR_TS + 2 * ONE_DAY,
    ]


def test_fixed_delta_generator_continues_from_latest_simulation_step(
    anchored_simulation,
):
    first_step_ts = ANCHOR_TS + timedelta(hours=12)
    SimulationStep.objects.create(
        simulation=anchored_simulation,
        step_no=1,
        simulation_timestamp=first_step_ts,
    )
    generator = FixedDeltaTimestampGenerator(
        anchored_simulation, start_step=2, time_delta=ONE_DAY
    )

    result = list(islice(generator, 2))

    assert result == [first_step_ts + ONE_DAY, first_step_ts + 2 * ONE_DAY]


def test_fixed_delta_generator_consecutive_calls_match_batch(anchored_simulation):
    batch = list(
        islice(
            FixedDeltaTimestampGenerator(
                anchored_simulation, start_step=1, time_delta=ONE_DAY
            ),
            3,
        )
    )

    step_by_step = []
    for step_no in range(1, 4):
        ts = next(
            FixedDeltaTimestampGenerator(
                anchored_simulation, start_step=step_no, time_delta=ONE_DAY
            )
        )
        SimulationStep.objects.create(
            simulation=anchored_simulation,
            step_no=step_no,
            simulation_timestamp=ts,
        )
        step_by_step.append(ts)

    assert step_by_step == batch


def test_fixed_delta_generator_falls_back_when_no_prior_steps_exist(
    anchored_simulation,
):
    generator = FixedDeltaTimestampGenerator(
        anchored_simulation, start_step=3, time_delta=ONE_DAY
    )

    assert next(generator) == ANCHOR_TS + 2 * ONE_DAY


@override_settings(STEP_TIME_DELTA=timedelta(hours=6))
def test_fixed_delta_generator_uses_settings_delta_by_default(anchored_simulation):
    generator = FixedDeltaTimestampGenerator(anchored_simulation, start_step=1)

    assert list(islice(generator, 2)) == [ANCHOR_TS, ANCHOR_TS + timedelta(hours=6)]


def test_get_step_timestamp_generator_resolves_configured_class(anchored_simulation):
    generator = get_step_timestamp_generator(anchored_simulation, start_step=1)

    assert isinstance(generator, FixedDeltaTimestampGenerator)


@override_settings(
    STEP_TIMESTAMP_GENERATOR="tests.simulator.test_timestamp_generator._StubTimestampGenerator"
)
def test_get_step_timestamp_generator_swaps_via_settings(anchored_simulation):
    anchored_simulation.timestamp_generator = None

    generator = get_step_timestamp_generator(anchored_simulation, start_step=1)

    assert isinstance(generator, _StubTimestampGenerator)
    assert next(generator) == ANCHOR_TS + timedelta(minutes=1)


def test_get_step_timestamp_generator_prefers_simulation_override(
    anchored_simulation,
):
    anchored_simulation.timestamp_generator = (
        "tests.simulator.test_timestamp_generator._StubTimestampGenerator"
    )

    generator = get_step_timestamp_generator(anchored_simulation, start_step=1)

    assert isinstance(generator, _StubTimestampGenerator)
    assert next(generator) == ANCHOR_TS + timedelta(minutes=1)


def test_fixed_delta_generator_defaults_to_ninety_days(anchored_simulation):
    generator = FixedDeltaTimestampGenerator(anchored_simulation, start_step=1)

    assert list(islice(generator, 2)) == [ANCHOR_TS, ANCHOR_TS + timedelta(days=90)]


def test_fixed_delta_generator_accepts_days_kwarg(anchored_simulation):
    generator = FixedDeltaTimestampGenerator(anchored_simulation, start_step=1, days=30)

    assert list(islice(generator, 2)) == [ANCHOR_TS, ANCHOR_TS + timedelta(days=30)]


@pytest.mark.parametrize("bad_days", [0, -5])
def test_fixed_delta_generator_rejects_non_positive_days(anchored_simulation, bad_days):
    with pytest.raises(ValueError, match="at least 1"):
        FixedDeltaTimestampGenerator(anchored_simulation, start_step=1, days=bad_days)


def test_get_step_timestamp_generator_forwards_simulation_kwargs(
    anchored_simulation,
):
    anchored_simulation.timestamp_generator_kwargs = FixedDeltaGeneratorKwargs(days=30)

    generator = get_step_timestamp_generator(anchored_simulation, start_step=1)

    assert list(islice(generator, 2)) == [ANCHOR_TS, ANCHOR_TS + timedelta(days=30)]


def test_get_step_timestamp_generator_forwards_plain_dict_kwargs(anchored_simulation):
    sim_proxy = SimpleNamespace(
        simulation_start_date=ANCHOR_DATE,
        current_step=0,
        timestamp_generator=anchored_simulation.timestamp_generator,
        timestamp_generator_kwargs={"days": 14},
    )

    generator = get_step_timestamp_generator(sim_proxy, start_step=1)

    assert list(islice(generator, 2)) == [ANCHOR_TS, ANCHOR_TS + timedelta(days=14)]


def test_ea_assessment_generator_is_iterator(anchored_simulation):
    generator = EaAssessmentTimestampGenerator(anchored_simulation)

    assert isinstance(generator, Iterator)
    assert iter(generator) is generator


def test_ea_assessment_generator_yields_publication_dates_in_step_order(
    anchored_simulation, ea_assessment_factory
):
    ea_assessment_factory(1, date(2020, 3, 24))
    ea_assessment_factory(2, date(2021, 8, 6))
    generator = EaAssessmentTimestampGenerator(anchored_simulation, start_step=1)

    assert list(generator) == [
        datetime(2020, 3, 24, 0, 0, tzinfo=UTC),
        datetime(2021, 8, 6, 0, 0, tzinfo=UTC),
    ]


def test_ea_assessment_generator_defaults_start_step_to_next_current_step(
    anchored_simulation, ea_assessment_factory
):
    ea_assessment_factory(1, date(2020, 3, 24))
    ea_assessment_factory(2, date(2021, 8, 6))
    anchored_simulation.current_step = 1
    anchored_simulation.save(update_fields=["current_step"])
    generator = EaAssessmentTimestampGenerator(anchored_simulation)

    assert list(generator) == [datetime(2021, 8, 6, 0, 0, tzinfo=UTC)]


def test_ea_assessment_generator_stops_when_step_lacks_assessment(
    anchored_simulation,
):
    SimulationStep.objects.create(
        simulation=anchored_simulation, step_no=1, simulation_timestamp=ANCHOR_TS
    )
    generator = EaAssessmentTimestampGenerator(anchored_simulation, start_step=1)

    with pytest.raises(StopIteration):
        next(generator)


def test_get_step_timestamp_generator_resolves_ea_assessment_generator(
    anchored_simulation, ea_assessment_factory
):
    ea_assessment_factory(1, date(2020, 3, 24))
    anchored_simulation.timestamp_generator = (
        "simulator.timestamps.EaAssessmentTimestampGenerator"
    )

    generator = get_step_timestamp_generator(anchored_simulation, start_step=1)

    assert isinstance(generator, EaAssessmentTimestampGenerator)
    assert next(generator) == datetime(2020, 3, 24, 0, 0, tzinfo=UTC)
