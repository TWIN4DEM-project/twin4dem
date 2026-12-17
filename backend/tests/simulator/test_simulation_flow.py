from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

import pytest
from celery import Task
from django.conf import settings

from common.dto import SimulationStepResult
from common.models import (
    FixedDeltaGeneratorKwargs,
    Institution,
    InstitutionBranch,
    PartyPosition,
    PartyPositionType,
    Person,
    Simulation,
    SimulationLogEntry,
    SimulationStep,
)
from simulator.db import GovernmentDbAdapter
from simulator.db._adapter import CouncilDbAdapter, ParliamentDbAdapter
from simulator.persistence import get_simulation_persistence
from simulator.tasks import executive_submodel, run_simulation, subsequent_submodel


def _configure_approving_cabinet(
    simulation: Simulation, *, legislative_path_probability: float
) -> None:
    simulation.office_retention_sensitivity = 25.0
    simulation.save(update_fields=["office_retention_sensitivity"])
    simulation.user_settings.legislative_path_probability = legislative_path_probability
    simulation.user_settings.government_probability_for = 1.0
    simulation.user_settings.abstention_threshold = 0.0
    simulation.user_settings.save(
        update_fields=[
            "abstention_threshold",
            "government_probability_for",
            "legislative_path_probability",
        ]
    )


def _dispatch_steps(simulation: Simulation, step_count: int, anchor: datetime):
    with patch("simulator.tasks.chain", spec=Task) as chain_mock:
        run_simulation.delay(
            "test-channel",
            simulation.id,
            step_count=step_count,
            data={"validAt": anchor.isoformat().replace("+00:00", "Z")},
        )
    return [
        call_obj.args[0].args[0]
        for call_obj in chain_mock.call_args_list
        if call_obj.args and hasattr(call_obj.args[0], "args")
    ]


def _run_and_persist_step(step_input: dict) -> dict:
    step_result = executive_submodel.delay(step_input).get()
    step_result = subsequent_submodel.delay(step_result).get()
    get_simulation_persistence().persist_step(step_result)
    return step_result


@pytest.mark.django_db
def test_step_by_step_simulation_persists_flow(load_simulation):
    simulation = load_simulation(
        "complete/legislative_simulation.json", simulation_id=1
    )
    _configure_approving_cabinet(simulation, legislative_path_probability=1.0)
    persistence = get_simulation_persistence()
    base_ts = datetime(2026, 1, 13, 0, 0, tzinfo=UTC)
    for step_no in range(1, 4):
        step = SimulationStep.objects.create(
            simulation=simulation,
            step_no=step_no,
            simulation_timestamp=base_ts + (step_no - 1) * settings.STEP_TIME_DELTA,
        )
        step_input = SimulationStepResult(
            step_no=step_no, simulation_id=simulation.id, results=[]
        ).model_dump(mode="json", by_alias=True)

        step_result = executive_submodel.delay(step_input).get()
        assert step_result["results"][-1]["approved"] is True
        step_result = subsequent_submodel.delay(step_result).get()
        persistence.persist_step(step_result)

        simulation.refresh_from_db()
        assert simulation.current_step == step_no
        assert (
            SimulationLogEntry.objects.filter(step__simulation=simulation).count()
            == step_no
        )
        log_entry = SimulationLogEntry.objects.get(step=step)
        assert log_entry.submodels.count() == len(step_result["results"])


@pytest.mark.django_db
def test_simulation_flow_persists_advancing_simulation_timestamps(load_simulation):
    simulation = load_simulation(
        "complete/legislative_simulation.json", simulation_id=1
    )
    _configure_approving_cabinet(simulation, legislative_path_probability=1.0)
    anchor = datetime(2024, 6, 1, 0, 0, tzinfo=UTC)

    for step_input in _dispatch_steps(simulation, 3, anchor):
        _run_and_persist_step(step_input)

    step_timestamps = list(
        SimulationStep.objects.filter(simulation=simulation)
        .order_by("step_no")
        .values_list("simulation_timestamp", flat=True)
    )
    assert step_timestamps == [
        anchor,
        anchor + settings.STEP_TIME_DELTA,
        anchor + 2 * settings.STEP_TIME_DELTA,
    ]
    assert SimulationLogEntry.objects.filter(step__simulation=simulation).count() == 3


@pytest.fixture
def temporal_simulation(test_settings, default_country, default_timeline):
    Institution.objects.filter(kind__country=default_country).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    sim = Simulation.objects.create(
        pk=99,
        user_settings=test_settings,
        country=default_country,
        timeline=default_timeline,
    )
    _configure_approving_cabinet(sim, legislative_path_probability=1.0)
    return sim


@pytest.fixture
def legislative_temporal_world(
    temporal_simulation,
    default_country,
    make_institution,
    add_office_span,
    add_party_position,
):
    day1, day2 = (2022, 1, 1), (2022, 1, 2)
    cab1 = make_institution(
        InstitutionBranch.EXECUTIVE, "c1", size=2, valid_from=day1, valid_to=day2
    )
    cab2 = make_institution(InstitutionBranch.EXECUTIVE, "c2", size=3, valid_from=day2)
    pm = Person.objects.create(name="PM", country=default_country)
    add_office_span(cab1, "PM", person=pm, is_head=True, valid_from=day1, valid_to=day2)
    leaving = add_office_span(cab1, "Leaving", valid_from=day1, valid_to=day2)
    add_office_span(cab2, "PM", person=pm, is_head=True, valid_from=day2)
    p1 = make_institution(
        InstitutionBranch.LEGISLATIVE, "p1", size=4, valid_from=day1, valid_to=day2
    )
    p2 = make_institution(InstitutionBranch.LEGISLATIVE, "p2", size=6, valid_from=day2)
    add_party_position(
        "Alpha", PartyPositionType.MAJORITY, chamber=p1, valid_from=day1, valid_to=day2
    )
    add_party_position("Beta", PartyPositionType.MAJORITY, chamber=p2, valid_from=day2)
    return temporal_simulation, pm, leaving.person, day1, day2


@pytest.mark.django_db
def test_temporal_transitions_update_cabinet_parliament_and_person_prev_votes(
    legislative_temporal_world,
):
    sim, pm, leaving, day1, _ = legislative_temporal_world
    in1, in2 = _dispatch_steps(sim, 2, datetime(*day1, tzinfo=UTC))

    step1 = _run_and_persist_step(in1)
    gov_step2 = GovernmentDbAdapter().convert(sim.id, step_no=2)
    parl_step2 = ParliamentDbAdapter().convert(sim.id, step_no=2)
    step2 = _run_and_persist_step(in2)

    assert set(step1["results"][0]["votes"]) == {str(pm.id), str(leaving.id)}
    assert set(step2["results"][0]["votes"]) == {str(pm.id), "-1", "-2"}
    assert gov_step2.prev_votes == step1["results"][0]["votes"]
    assert len(step1["results"][1]["votes"]) == 4
    assert len(step2["results"][1]["votes"]) == 6
    assert parl_step2.prev_votes == step1["results"][1]["votes"]
    assert {mp.P_i for mp in parl_step2.mps} == {"Beta", "opposition"}


@pytest.mark.django_db
def test_decree_path_temporal_flow_tracks_court_person_prev_votes(
    temporal_simulation, make_institution, add_office_span
):
    _configure_approving_cabinet(temporal_simulation, legislative_path_probability=0.0)
    day1, day2 = (2022, 1, 1), (2022, 1, 2)
    make_institution(InstitutionBranch.EXECUTIVE, "cab", size=2, valid_from=day1)
    court = make_institution(
        InstitutionBranch.JUDICIARY, "court", size=3, valid_from=day1
    )
    pres = add_office_span(court, "Pres", is_head=True, valid_from=day1)
    judge_a = add_office_span(court, "JudgeA", valid_from=day1, valid_to=day2)
    judge_b = add_office_span(court, "JudgeB", valid_from=day2)
    in1, in2 = _dispatch_steps(temporal_simulation, 2, datetime(*day1, tzinfo=UTC))

    step1 = _run_and_persist_step(in1)
    council_step2 = CouncilDbAdapter().convert(temporal_simulation.id, step_no=2)
    step2 = _run_and_persist_step(in2)

    assert set(step1["results"][1]["votes"]) == {
        str(pres.person.id),
        str(judge_a.person.id),
        "-1",
    }
    assert set(step2["results"][1]["votes"]) == {
        str(pres.person.id),
        str(judge_b.person.id),
        "-1",
    }
    assert council_step2.prev_votes == step1["results"][1]["votes"]


@pytest.mark.django_db
def test_next_step_calls_retain_simulation_start_date_and_interval_kwargs(
    test_settings, default_country, default_timeline
):
    sim = Simulation.objects.create(
        user_settings=test_settings,
        country=default_country,
        timeline=default_timeline,
        simulation_start_date=date(2018, 5, 1),
        timestamp_generator_kwargs=FixedDeltaGeneratorKwargs(days=30),
    )
    _configure_approving_cabinet(sim, legislative_path_probability=1.0)

    for _ in range(2):
        with patch("simulator.tasks.chain", spec=Task) as chain_mock:
            run_simulation.delay("test-channel", sim.id, step_count=1)
        step_input = chain_mock.call_args_list[0].args[0].args[0]
        _run_and_persist_step(step_input)

    step_timestamps = list(
        SimulationStep.objects.filter(simulation=sim)
        .order_by("step_no")
        .values_list("simulation_timestamp", flat=True)
    )
    day_one = datetime(2018, 5, 1, 0, 0, tzinfo=UTC)
    assert step_timestamps == [day_one, day_one + timedelta(days=30)]
