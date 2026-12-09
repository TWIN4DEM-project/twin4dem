from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import islice

import pytest
from django.test import override_settings

from common.models import Simulation, SimulationLogEntry
from simulator.timestamps import (
    FixedDeltaTimestampGenerator,
    StepTimestampGenerator,
    get_step_timestamp_generator,
)


ANCHOR_TS = datetime(2024, 1, 15, 9, 0, tzinfo=UTC)
ONE_DAY = timedelta(days=1)


class _StubTimestampGenerator(StepTimestampGenerator):
    def __init__(self, simulation: Simulation, start_step: int | None = None) -> None:
        super().__init__(simulation, start_step=start_step)
        self._offset = 0

    def __next__(self) -> datetime:
        ts = self._simulation.valid_at + timedelta(
            minutes=self._start_step + self._offset
        )
        self._offset += 1
        return ts


@pytest.fixture
def anchored_simulation(simulation):
    simulation.valid_at = ANCHOR_TS
    simulation.save(update_fields=["valid_at"])
    return simulation


def test_step_timestamp_generator_is_iterator(anchored_simulation):
    generator = FixedDeltaTimestampGenerator(anchored_simulation, time_delta=ONE_DAY)

    assert isinstance(generator, Iterator)
    assert iter(generator) is generator


def test_step_timestamp_generator_is_abstract(anchored_simulation):
    with pytest.raises(TypeError):
        StepTimestampGenerator(anchored_simulation)


def test_fixed_delta_generator_anchors_step_one_on_simulation_valid_at(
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


def test_fixed_delta_generator_continues_from_latest_logged_step(anchored_simulation):
    first_logged = ANCHOR_TS + timedelta(hours=12)
    SimulationLogEntry.objects.create(
        simulation=anchored_simulation,
        step_no=1,
        approved=True,
        valid_at=first_logged,
    )
    generator = FixedDeltaTimestampGenerator(
        anchored_simulation, start_step=2, time_delta=ONE_DAY
    )

    result = list(islice(generator, 2))

    assert result == [first_logged + ONE_DAY, first_logged + 2 * ONE_DAY]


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
        SimulationLogEntry.objects.create(
            simulation=anchored_simulation,
            step_no=step_no,
            approved=True,
            valid_at=ts,
        )
        step_by_step.append(ts)

    assert step_by_step == batch


def test_fixed_delta_generator_falls_back_when_prior_logs_lack_valid_at(
    anchored_simulation,
):
    SimulationLogEntry.objects.create(
        simulation=anchored_simulation,
        step_no=1,
        approved=True,
        valid_at=None,
    )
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
    generator = get_step_timestamp_generator(anchored_simulation, start_step=1)

    assert isinstance(generator, _StubTimestampGenerator)
    assert next(generator) == ANCHOR_TS + timedelta(minutes=1)
