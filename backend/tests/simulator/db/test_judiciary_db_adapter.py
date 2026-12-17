import pytest

from common.models import (
    Institution,
    InstitutionBranch,
    InstitutionKind,
    PartyPosition,
    PartyPositionType,
    SimulationStep,
    SubmodelType,
)
from simulator.db._adapter import CouncilDbAdapter
from simulator.db._resolvers import AmbiguousResolutionError

pytestmark = pytest.mark.django_db


@pytest.fixture
def sut():
    return CouncilDbAdapter()


@pytest.mark.parametrize(
    "submodel_type,aggrandisement_path,votes",
    [(SubmodelType.JUDICIARY, "decree", {"-1": 1, "50": 0})],
    indirect=True,
)
def test_convert_sets_expected_basic_council_properties(
    sut, world_simulation, step_factory, test_settings, previous_votes, dt
):
    step_factory(step_no=2, simulation_timestamp=dt(2022))

    council = sut.convert(world_simulation.id, step_no=2)

    assert council.alpha == world_simulation.social_influence_susceptibility
    assert council.gamma == world_simulation.office_retention_sensitivity
    assert council.epsilon == test_settings.abstention_threshold
    assert council.prev_votes == previous_votes
    assert len(council.judges) == 5


def test_convert_council_raises_when_step_missing(sut, world_simulation):
    with pytest.raises(SimulationStep.DoesNotExist):
        sut.convert(world_simulation.id, step_no=1)


def test_convert_returns_judges_with_expected_attributes_and_complete_network(
    sut, world_simulation, step_factory, dt
):
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    council = sut.convert(world_simulation.id, step_no=1)

    assert sum(j.is_president for j in council.judges) == 1
    for judge in council.judges:
        assert judge.T_i == "Judge"
        assert judge.P_i in {"majority", "opposition"}
        assert judge.belief.o_sup1 == 0.0
        assert judge.belief.o_sup2 == 0.0
        assert judge.id not in council.network[judge.id]
        assert len(set(council.network[judge.id])) == len(council.judges) - 1


def test_falls_back_to_institution_kind_and_settings_when_no_court(
    sut, world_simulation, step_factory, default_country, test_settings, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.JUDICIARY
    ).delete()
    test_settings.court_probability_for = 1.0
    test_settings.save(update_fields=["court_probability_for"])
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    council = sut.convert(world_simulation.id, step_no=1)

    assert [j.id for j in council.judges] == [-1, -2, -3, -4, -5]
    assert all(j.belief.o_i == 1.0 for j in council.judges)


def test_resolves_partial_office_spans_and_synthetic_judges(
    sut,
    world_simulation,
    step_factory,
    default_country,
    make_institution,
    add_office_span,
    dt,
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.JUDICIARY
    ).delete()
    court = make_institution(
        InstitutionBranch.JUDICIARY,
        "dyn-court",
        size=4,
        payload={"probability_for": 1.0},
        valid_from=(2020,),
    )
    pres = add_office_span(court, "President", is_head=True, valid_from=(2020,))
    side = add_office_span(court, "Associate", is_head=False, valid_from=(2020,))
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    council = sut.convert(world_simulation.id, step_no=1)

    by_id = {j.id: j for j in council.judges}
    assert set(by_id) == {pres.person.id, side.person.id, -1, -2}
    assert by_id[pres.person.id].is_president is True
    assert by_id[pres.person.id].S_i == 1.0
    assert all(j.belief.o_i == 1.0 for j in council.judges)


def test_raises_when_court_spans_exceed_size(
    sut,
    world_simulation,
    step_factory,
    default_country,
    make_institution,
    add_office_span,
    dt,
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.JUDICIARY
    ).delete()
    court = make_institution(
        InstitutionBranch.JUDICIARY, "small", size=1, valid_from=(2020,)
    )
    add_office_span(court, "J1", valid_from=(2020,))
    add_office_span(court, "J2", valid_from=(2020,))
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    with pytest.raises(AmbiguousResolutionError):
        sut.convert(world_simulation.id, step_no=1)


def test_distributes_party_labels_and_falls_back_without_chamber(
    sut,
    world_simulation,
    step_factory,
    default_country,
    make_institution,
    add_party_position,
    dt,
):
    Institution.objects.filter(kind__country=default_country).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    chamber = make_institution(
        InstitutionBranch.LEGISLATIVE, "parl", size=10, valid_from=(2020,)
    )
    make_institution(InstitutionBranch.JUDICIARY, "court", size=4, valid_from=(2020,))
    add_party_position(
        "MajParty", PartyPositionType.MAJORITY, chamber=chamber, valid_from=(2020,)
    )
    add_party_position(
        "IndParty", PartyPositionType.INDEPENDENT, chamber=chamber, valid_from=(2020,)
    )
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    council = sut.convert(world_simulation.id, step_no=1)

    assert [j.P_i for j in council.judges] == [
        "MajParty",
        "MajParty",
        "IndParty",
        "IndParty",
    ]


def test_falls_back_when_no_legislative_kind_exists(
    sut, world_simulation, step_factory, default_country, dt
):
    InstitutionKind.objects.filter(
        country=default_country, branch=InstitutionBranch.LEGISLATIVE
    ).delete()
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    council = sut.convert(world_simulation.id, step_no=1)

    assert {j.P_i for j in council.judges} == {"majority", "opposition"}


def test_defaults_to_latest_simulation_step_when_step_no_omitted(
    sut, world_simulation, step_factory, default_country, make_institution, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.JUDICIARY
    ).delete()
    make_institution(
        InstitutionBranch.JUDICIARY,
        "early",
        size=3,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    make_institution(InstitutionBranch.JUDICIARY, "late", size=7, valid_from=(2023,))
    step_factory(step_no=1, simulation_timestamp=dt(2021))

    council = sut.convert(world_simulation.id)

    assert len(council.judges) == 3


def test_convert_without_judiciary_kind_raises(
    sut, world_simulation, step_factory, default_country, dt
):
    InstitutionKind.objects.filter(
        country=default_country, branch=InstitutionBranch.JUDICIARY
    ).delete()
    step_factory(step_no=1, simulation_timestamp=dt(2022))

    with pytest.raises(ValueError, match="judiciary"):
        sut.convert(world_simulation.id, step_no=1)


def test_is_deterministic_across_repeated_conversions(
    sut, world_simulation, step_factory, dt
):
    step_factory(step_no=1, simulation_timestamp=dt(2022))
    first = sut.convert(world_simulation.id, step_no=1)
    second = sut.convert(world_simulation.id, step_no=1)

    assert [(j.id, j.belief.o_i, j.W) for j in first.judges] == [
        (j.id, j.belief.o_i, j.W) for j in second.judges
    ]
    assert first.network == second.network
