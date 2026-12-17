import pytest

from common.models import (
    Institution,
    InstitutionBranch,
    PartyPosition,
    PartyPositionType,
    SimulationStep,
    SubmodelType,
)
from simulator.db._adapter import ParliamentDbAdapter

pytestmark = pytest.mark.django_db


@pytest.fixture
def sut():
    return ParliamentDbAdapter()


@pytest.mark.parametrize(
    "submodel_type,aggrandisement_path,votes",
    [(SubmodelType.LEGISLATIVE, "legislative act", {"-1": 1, "-2": 0})],
    indirect=True,
)
def test_convert_parliament_has_expected_global_params(
    sut, world_simulation, step_factory, test_settings, previous_votes, dt
):
    step_factory(step_no=2, simulation_timestamp=dt(2022))

    result = sut.convert(world_simulation.id, step_no=2)

    assert result.alpha == world_simulation.social_influence_susceptibility
    assert result.gamma == world_simulation.office_retention_sensitivity
    assert result.epsilon == test_settings.abstention_threshold
    assert result.n_party == 2
    assert result.n_sits == [51, 49]
    assert len(result.mps) == 100
    assert result.prev_votes == previous_votes


def test_convert_parliament_raises_when_step_missing(sut, world_simulation):
    with pytest.raises(SimulationStep.DoesNotExist):
        sut.convert(world_simulation.id, step_no=1)


def test_convert_parliament_members_have_synthetic_ids_and_zero_influence(
    sut, world_simulation, step_factory, dt
):
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    result = sut.convert(world_simulation.id, step_no=1)

    assert [mp.id for mp in result.mps] == [-idx for idx in range(1, 101)]
    assert all(mp.S_i == 0.0 for mp in result.mps)
    assert all(mp.belief.o_sup2 == 0.0 for mp in result.mps)


def test_convert_parliament_marks_one_head_per_party(
    sut, world_simulation, step_factory, majority_party, opposition_party, dt
):
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    result = sut.convert(world_simulation.id, step_no=1)

    heads = [mp for mp in result.mps if mp.is_head]
    assert {mp.P_i for mp in heads} == {majority_party.label, opposition_party.label}
    assert len(heads) == 2


def test_convert_parliament_sets_support_group_1_by_bloc(
    sut, world_simulation, step_factory, majority_party, opposition_party, dt
):
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    result = sut.convert(world_simulation.id, step_no=1)

    maj_mps = [mp for mp in result.mps if mp.P_i == majority_party.label]
    opp_mps = [mp for mp in result.mps if mp.P_i == opposition_party.label]
    assert all(mp.belief.o_sup1 == 1.0 for mp in maj_mps)
    assert all(mp.belief.o_sup1 == 0.0 for mp in opp_mps)


def test_falls_back_to_institution_kind_and_bloc_labels(
    sut, world_simulation, step_factory, default_country, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.LEGISLATIVE
    ).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    result = sut.convert(world_simulation.id, step_no=1)

    assert len(result.mps) == 100
    assert result.n_sits == [51, 49]
    assert {mp.P_i for mp in result.mps} == {"majority", "opposition"}


def test_resolves_changing_chamber_and_party_positions_over_step_timestamp(
    sut,
    world_simulation,
    step_factory,
    default_country,
    make_institution,
    add_party_position,
    dt,
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.LEGISLATIVE
    ).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    c1 = make_institution(
        InstitutionBranch.LEGISLATIVE,
        "parl-1",
        size=10,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    c2 = make_institution(
        InstitutionBranch.LEGISLATIVE, "parl-2", size=20, valid_from=(2023,)
    )
    add_party_position(
        "PartyA", PartyPositionType.MAJORITY, chamber=c1, valid_from=(2020,)
    )
    add_party_position(
        "PartyB", PartyPositionType.INDEPENDENT, chamber=c2, valid_from=(2023,)
    )
    step_factory(step_no=1, simulation_timestamp=dt(2022))
    step_factory(step_no=2, simulation_timestamp=dt(2024))

    early = sut.convert(world_simulation.id, step_no=1)
    late = sut.convert(world_simulation.id, step_no=2)

    assert len(early.mps) == 10
    assert {mp.P_i for mp in early.mps} == {"PartyA", "opposition"}
    assert len(late.mps) == 20
    assert {mp.P_i for mp in late.mps} == {"majority", "PartyB"}


def test_defaults_to_latest_simulation_step_when_step_no_omitted(
    sut, world_simulation, step_factory, default_country, make_institution, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.LEGISLATIVE
    ).delete()
    make_institution(
        InstitutionBranch.LEGISLATIVE,
        "early",
        size=8,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    make_institution(InstitutionBranch.LEGISLATIVE, "late", size=12, valid_from=(2023,))
    step_factory(step_no=1, simulation_timestamp=dt(2021))

    result = sut.convert(world_simulation.id)

    assert len(result.mps) == 8


def test_uses_chamber_payload_probabilities(
    sut, world_simulation, step_factory, default_country, make_institution, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.LEGISLATIVE
    ).delete()
    make_institution(
        InstitutionBranch.LEGISLATIVE,
        "custom",
        size=10,
        payload={"majority_probability_for": 1.0, "opposition_probability_for": 0.0},
        valid_from=(2020,),
    )
    PartyPosition.objects.filter(party__country=default_country).delete()
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    result = sut.convert(world_simulation.id, step_no=1)

    assert all(mp.belief.o_i == 1.0 for mp in result.mps if mp.P_i == "majority")
    assert all(mp.belief.o_i == 0.0 for mp in result.mps if mp.P_i == "opposition")


def test_is_deterministic_across_repeated_conversions(
    sut, world_simulation, step_factory, dt
):
    step_factory(step_no=1, simulation_timestamp=dt(2022))
    first = sut.convert(world_simulation.id, step_no=1)
    second = sut.convert(world_simulation.id, step_no=1)

    assert [(mp.id, mp.belief.o_i, mp.W) for mp in first.mps] == [
        (mp.id, mp.belief.o_i, mp.W) for mp in second.mps
    ]
