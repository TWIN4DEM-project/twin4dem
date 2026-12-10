import pytest

from common.models import (
    CabinetPayload,
    ChamberPayload,
    CourtPayload,
    Institution,
    InstitutionBranch,
    OfficeHolding,
    OfficeSpan,
    PartyPositionType,
    Person,
    Simulation,
    UserSettings,
)
from simulator.db._generators import AgentGenerator
from simulator.db._resolvers import AmbiguousResolutionError, SeatAssignment

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_span(default_country, make_institution, dt):
    inst = make_institution(InstitutionBranch.EXECUTIVE, "gen-cab", size=4)

    def _(name: str, *, is_head: bool = False, institution: Institution = inst):
        person = Person.objects.create(name=name, country=default_country)
        holding = OfficeHolding.objects.create(person=person)
        return OfficeSpan.objects.create_for(
            holding,
            institution=institution,
            is_head=is_head,
            valid_from=dt(2020),
        )

    return _


@pytest.fixture
def second_simulation(test_settings, default_country, default_timeline) -> Simulation:
    return Simulation.objects.create(
        pk=43,
        user_settings=test_settings,
        country=default_country,
        timeline=default_timeline,
    )


def test_generates_synthetic_ministers_when_no_spans(world_simulation):
    seats = [SeatAssignment("GovParty", PartyPositionType.MAJORITY, 3)]
    payload = CabinetPayload(connectivity_degree=2, probability_for=0.6)

    ministers = AgentGenerator(world_simulation).generate_ministers(
        3, [], seats, payload, step_no=1
    )

    assert [m.id for m in ministers] == [-1, -2, -3]
    assert sum(m.is_pm for m in ministers) == 1
    assert {m.P_i for m in ministers} == {"GovParty"}
    assert all(m.T_i == "Minister" for m in ministers)
    assert all(m.belief.o_sup2 == 1.0 for m in ministers)


def test_combines_office_spans_and_synthetic_ministers(world_simulation, make_span):
    pm_span = make_span("Alice", is_head=True)
    m_span = make_span("Bob", is_head=False)
    seats = [SeatAssignment("majority", PartyPositionType.MAJORITY, 4)]
    payload = CabinetPayload(connectivity_degree=2, probability_for=0.5)

    ministers = AgentGenerator(world_simulation).generate_ministers(
        4, [m_span, pm_span], seats, payload, step_no=1
    )

    by_id = {m.id: m for m in ministers}
    assert set(by_id) == {pm_span.person.id, m_span.person.id, -1, -2}
    assert by_id[pm_span.person.id].is_pm is True
    assert by_id[pm_span.person.id].S_i == 1.0
    assert sum(m.is_pm for m in ministers) == 1


def test_picks_random_pm_when_no_span_is_head(world_simulation, make_span):
    s1 = make_span("Alice", is_head=False)
    s2 = make_span("Bob", is_head=False)
    seats = [SeatAssignment("majority", PartyPositionType.MAJORITY, 3)]
    payload = CabinetPayload(connectivity_degree=2, probability_for=0.5)

    ministers = AgentGenerator(world_simulation).generate_ministers(
        3, [s1, s2], seats, payload, step_no=2
    )

    heads = [m for m in ministers if m.is_pm]
    assert len(heads) == 1
    assert heads[0].S_i == 1.0


def test_picks_random_president_when_no_judge_span_is_head(world_simulation, make_span):
    s1 = make_span("J1", is_head=False)
    seats = [SeatAssignment("majority", PartyPositionType.MAJORITY, 2)]
    payload = CourtPayload(probability_for=0.5)

    judges = AgentGenerator(world_simulation).generate_judges(
        2, [s1], seats, payload, step_no=1
    )

    assert sum(j.is_president for j in judges) == 1


def test_raises_when_spans_exceed_size(world_simulation, make_span):
    spans = [make_span("A"), make_span("B"), make_span("C")]
    seats = [SeatAssignment("majority", PartyPositionType.MAJORITY, 2)]
    payload = CabinetPayload(connectivity_degree=1, probability_for=0.5)

    with pytest.raises(AmbiguousResolutionError):
        AgentGenerator(world_simulation).generate_ministers(2, spans, seats, payload)


def test_raises_when_multiple_head_spans_provided(world_simulation, make_span):
    spans = [make_span("A", is_head=True), make_span("B", is_head=True)]
    seats = [SeatAssignment("majority", PartyPositionType.MAJORITY, 2)]
    payload = CabinetPayload(connectivity_degree=1, probability_for=0.5)

    with pytest.raises(AmbiguousResolutionError):
        AgentGenerator(world_simulation).generate_ministers(2, spans, seats, payload)


def test_raises_when_seat_total_mismatches_size(world_simulation):
    seats = [SeatAssignment("majority", PartyPositionType.MAJORITY, 2)]
    payload = CabinetPayload(connectivity_degree=1, probability_for=0.5)

    with pytest.raises(ValueError, match="expected 3"):
        AgentGenerator(world_simulation).generate_ministers(3, [], seats, payload)


def test_returns_empty_agents_when_size_is_zero(world_simulation):
    gen = AgentGenerator(world_simulation)
    assert gen.generate_ministers(0, [], [], CabinetPayload()) == []
    assert gen.generate_mps([], ChamberPayload()) == []
    assert gen.generate_judges(0, [], [], CourtPayload()) == []


def test_generates_mps_with_one_head_per_party(world_simulation):
    seats = [
        SeatAssignment("Alpha", PartyPositionType.MAJORITY, 3),
        SeatAssignment("Beta", PartyPositionType.OPPOSITION, 2),
    ]
    payload = ChamberPayload(
        majority_probability_for=0.8, opposition_probability_for=0.2
    )

    mps = AgentGenerator(world_simulation).generate_mps(seats, payload, step_no=1)

    assert [mp.id for mp in mps] == [-1, -2, -3, -4, -5]
    assert [mp.P_i for mp in mps] == ["Alpha", "Alpha", "Alpha", "Beta", "Beta"]
    assert [mp.is_head for mp in mps] == [True, False, False, True, False]
    assert all(mp.S_i == 0.0 for mp in mps)
    assert all(mp.belief.o_sup2 == 0.0 for mp in mps)
    assert all(mp.belief.o_sup1 == 1.0 for mp in mps[:3])
    assert all(mp.belief.o_sup1 == 0.0 for mp in mps[3:])


def test_generates_judges_with_spans_and_synthetic_ids(world_simulation, make_span):
    pres = make_span("Pres", is_head=True)
    seats = [
        SeatAssignment("Maj", PartyPositionType.MAJORITY, 2),
        SeatAssignment("Opp", PartyPositionType.OPPOSITION, 1),
    ]
    payload = CourtPayload(probability_for=0.5)

    judges = AgentGenerator(world_simulation).generate_judges(
        3, [pres], seats, payload, step_no=1
    )

    by_id = {j.id: j for j in judges}
    assert set(by_id) == {pres.person.id, -1, -2}
    assert by_id[pres.person.id].is_president is True
    assert by_id[pres.person.id].S_i == 1.0
    assert all(j.T_i == "Judge" for j in judges)
    assert all(j.belief.o_sup1 == 0.0 and j.belief.o_sup2 == 0.0 for j in judges)
    assert [j.P_i for j in judges] == ["Maj", "Maj", "Opp"]


def test_minister_and_judge_use_settings_fallback_when_payload_is_none(
    world_simulation, test_settings
):
    test_settings.government_probability_for = 1.0
    test_settings.court_probability_for = 1.0
    test_settings.save(
        update_fields=["government_probability_for", "court_probability_for"]
    )
    gen = AgentGenerator(world_simulation)
    seats = [SeatAssignment("m", PartyPositionType.MAJORITY, 2)]

    ministers = gen.generate_ministers(2, [], seats, CabinetPayload())
    judges = gen.generate_judges(2, [], seats, CourtPayload())

    assert all(m.belief.o_i == 1.0 and m.belief.o_sup1 == 1.0 for m in ministers)
    assert all(j.belief.o_i == 1.0 for j in judges)


def test_mp_uses_settings_fallback_when_chamber_payload_is_none(
    world_simulation, test_settings
):
    test_settings.parliament_majority_probability_for = 1.0
    test_settings.parliament_opposition_probability_for = 0.0
    test_settings.save(
        update_fields=[
            "parliament_majority_probability_for",
            "parliament_opposition_probability_for",
        ]
    )
    seats = [
        SeatAssignment("m", PartyPositionType.MAJORITY, 2),
        SeatAssignment("o", PartyPositionType.OPPOSITION, 2),
    ]

    mps = AgentGenerator(world_simulation).generate_mps(seats, ChamberPayload())

    assert all(mp.belief.o_i == 1.0 for mp in mps[:2])
    assert all(mp.belief.o_i == 0.0 for mp in mps[2:])


def test_generation_is_reproducible_for_same_seed_and_simulation(world_simulation):
    seats = [SeatAssignment("Gov", PartyPositionType.MAJORITY, 5)]
    payload = CabinetPayload(connectivity_degree=2, probability_for=0.5)

    first = AgentGenerator(world_simulation).generate_ministers(
        5, [], seats, payload, step_no=3
    )
    second = AgentGenerator(world_simulation).generate_ministers(
        5, [], seats, payload, step_no=3
    )

    assert first == second


def test_generation_varies_across_seeds_and_simulations(
    world_simulation, second_simulation, test_settings
):
    seats = [SeatAssignment("Gov", PartyPositionType.MAJORITY, 6)]
    payload = CabinetPayload(connectivity_degree=2, probability_for=0.5)
    baseline = AgentGenerator(world_simulation).generate_ministers(
        6, [], seats, payload, step_no=1
    )
    other_sim = AgentGenerator(second_simulation).generate_ministers(
        6, [], seats, payload, step_no=1
    )
    test_settings.seed = 999
    test_settings.save(update_fields=["seed"])
    other_seed = AgentGenerator(
        Simulation.objects.select_related("user_settings").get(pk=world_simulation.pk)
    ).generate_ministers(6, [], seats, payload, step_no=1)

    assert [m.W for m in baseline] != [m.W for m in other_sim]
    assert [m.W for m in baseline] != [m.W for m in other_seed]


def test_weights_and_influence_stay_stable_across_steps(world_simulation, make_span):
    span = make_span("Steady", is_head=False)
    seats = [SeatAssignment("Gov", PartyPositionType.MAJORITY, 3)]
    payload = CabinetPayload(connectivity_degree=2, probability_for=0.5)

    step1 = {
        m.id: m
        for m in AgentGenerator(world_simulation).generate_ministers(
            3, [span], seats, payload, step_no=1
        )
    }
    step2 = {
        m.id: m
        for m in AgentGenerator(world_simulation).generate_ministers(
            3, [span], seats, payload, step_no=2
        )
    }

    assert step1[span.person.id].W == step2[span.person.id].W
    assert step1[span.person.id].S_i == step2[span.person.id].S_i


def test_minister_network_handles_empty_and_single_cabinet(world_simulation):
    gen = AgentGenerator(world_simulation)
    solo = gen.generate_ministers(
        1,
        [],
        [SeatAssignment("Gov", PartyPositionType.MAJORITY, 1)],
        CabinetPayload(connectivity_degree=2, probability_for=0.5),
    )

    assert gen.build_minister_network([], 2) == {}
    assert gen.build_minister_network(solo, 2) == {solo[0].id: []}


@pytest.mark.parametrize("degree", [1, 2, 3, 10])
def test_minister_network_bounds_indegree_and_links_pm(world_simulation, degree):
    gen = AgentGenerator(world_simulation)
    ministers = gen.generate_ministers(
        6,
        [],
        [SeatAssignment("Gov", PartyPositionType.MAJORITY, 6)],
        CabinetPayload(connectivity_degree=degree, probability_for=0.5),
        step_no=1,
    )
    pm = next(m for m in ministers if m.is_pm)

    network = gen.build_minister_network(ministers, degree, step_no=1)

    assert set(network) == {m.id for m in ministers}
    for minister in ministers:
        neighbors = network[minister.id]
        assert minister.id not in neighbors
        assert len(neighbors) == len(set(neighbors))
        if not minister.is_pm:
            assert pm.id in neighbors
            assert 1 <= len(neighbors) <= degree


def test_minister_network_is_deterministic_for_same_step(world_simulation):
    gen = AgentGenerator(world_simulation)
    ministers = gen.generate_ministers(
        5,
        [],
        [SeatAssignment("Gov", PartyPositionType.MAJORITY, 5)],
        CabinetPayload(connectivity_degree=2, probability_for=0.5),
        step_no=1,
    )

    assert gen.build_minister_network(
        ministers, 2, step_no=1
    ) == gen.build_minister_network(ministers, 2, step_no=1)


def test_court_network_handles_empty_single_and_complete_graph(world_simulation):
    gen = AgentGenerator(world_simulation)
    solo = gen.generate_judges(
        1, [], [SeatAssignment("m", PartyPositionType.MAJORITY, 1)], CourtPayload()
    )
    full = gen.generate_judges(
        4, [], [SeatAssignment("m", PartyPositionType.MAJORITY, 4)], CourtPayload()
    )

    assert gen.build_court_network([]) == {}
    assert gen.build_court_network(solo) == {solo[0].id: []}
    net = gen.build_court_network(full)
    assert all(
        j.id not in net[j.id] and len(set(net[j.id])) == len(full) - 1 for j in full
    )


def test_user_settings_default_seed_is_zero(test_settings):
    assert test_settings.seed == UserSettings._meta.get_field("seed").default == 0
