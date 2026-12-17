from datetime import UTC, datetime

import pytest

from common.models import (
    Institution,
    InstitutionBranch,
    InstitutionKind,
    PartyPosition,
    PartyPositionType,
    SimulationLogEntry,
    SubmodelType,
)
from simulator.db import (
    GovernmentDbAdapter,
    SimulationSnapshotResolver,
)
from simulator.db._adapter import CouncilDbAdapter, ParliamentDbAdapter

pytestmark = pytest.mark.django_db


def _branch_map(params: list[dict]) -> dict[str, dict]:
    return {entry["type"]: entry[entry["type"]] for entry in params}


def test_resolve_returns_all_three_branches_for_new_simulation(world_simulation):
    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())

    assert set(params) == {"cabinet", "parliament", "court"}
    assert params["cabinet"]["label"] == "Testland government"
    assert params["parliament"]["label"] == "Testland parliament"
    assert params["court"]["label"] == "Testland court"


def test_resolve_falls_back_to_institution_kind_when_no_institutions(
    world_simulation, default_country
):
    Institution.objects.filter(kind__country=default_country).delete()

    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())

    assert params["cabinet"]["label"] == "government"
    assert len(params["cabinet"]["ministers"]) == 15
    assert len(params["parliament"]["members"]) == 100
    assert len(params["court"]["judges"]) == 5


def test_resolve_skips_branches_without_institution_kind(
    world_simulation, default_country
):
    InstitutionKind.objects.filter(
        country=default_country, branch=InstitutionBranch.JUDICIARY
    ).delete()

    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())

    assert set(params) == {"cabinet", "parliament"}


def test_resolve_uses_person_ids_and_names_for_active_office_spans(
    world_simulation, default_country, make_institution, add_office_span
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    cab = make_institution(
        InstitutionBranch.EXECUTIVE, "cab", size=3, valid_from=(2020,)
    )
    pm = add_office_span(cab, "Alice PM", is_head=True, valid_from=(2020,))
    world_simulation.valid_at = datetime(2022, 1, 1, tzinfo=UTC)
    world_simulation.save(update_fields=["valid_at"])

    cabinet = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())[
        "cabinet"
    ]
    by_id = {m["id"]: m for m in cabinet["ministers"]}

    assert set(by_id) == {pm.person.id, -1, -2}
    assert by_id[pm.person.id]["label"] == "Alice PM"
    assert by_id[pm.person.id]["isPrimeMinister"] is True


def test_resolve_tracks_latest_logged_step_timestamp_and_ids(
    world_simulation, default_country, make_institution, add_office_span
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    cab1 = make_institution(
        InstitutionBranch.EXECUTIVE,
        "cab1",
        size=2,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    cab2 = make_institution(
        InstitutionBranch.EXECUTIVE, "cab2", size=2, valid_from=(2023,)
    )
    p1 = add_office_span(cab1, "Early PM", is_head=True, valid_from=(2020,))
    p2 = add_office_span(cab2, "Late PM", is_head=True, valid_from=(2023,))
    SimulationLogEntry.objects.create(
        simulation=world_simulation,
        step_no=2,
        approved=True,
        last_decision_type=SubmodelType.EXECUTIVE,
        valid_at=datetime(2024, 1, 1, tzinfo=UTC),
    )

    cabinet = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())[
        "cabinet"
    ]
    by_id = {m["id"]: m for m in cabinet["ministers"]}

    assert cabinet["label"] == "cab2"
    assert p1.person.id not in by_id
    assert p2.person.id in by_id


def test_resolve_agent_ids_match_db_adapters_for_step(world_simulation, dt):
    at = dt(2022)
    SimulationLogEntry.objects.create(
        simulation=world_simulation,
        step_no=3,
        approved=True,
        last_decision_type=SubmodelType.EXECUTIVE,
        valid_at=at,
    )

    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())
    gov = GovernmentDbAdapter().convert(world_simulation.id, step_no=3, valid_at=at)
    parl = ParliamentDbAdapter().convert(world_simulation.id, step_no=3, valid_at=at)
    council = CouncilDbAdapter().convert(world_simulation.id, step_no=3, valid_at=at)

    assert [m["id"] for m in params["cabinet"]["ministers"]] == [
        m.id for m in gov.ministers
    ]
    assert [m["id"] for m in params["parliament"]["members"]] == [
        mp.id for mp in parl.mps
    ]
    assert [j["id"] for j in params["court"]["judges"]] == [
        j.id for j in council.judges
    ]


def test_resolve_minister_and_court_networks_are_symmetric(world_simulation):
    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())
    for group_key in ("ministers", "judges"):
        branch = "cabinet" if group_key == "ministers" else "court"
        by_id = {agent["id"]: agent for agent in params[branch][group_key]}
        for agent in by_id.values():
            for target_id in agent["neighboursOut"]:
                assert agent["id"] in by_id[target_id]["neighboursIn"]
            for source_id in agent["neighboursIn"]:
                assert agent["id"] in by_id[source_id]["neighboursOut"]


def test_resolve_maps_independent_party_position_to_opposition(
    world_simulation, default_country, make_institution, add_party_position
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.LEGISLATIVE
    ).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    chamber = make_institution(
        InstitutionBranch.LEGISLATIVE, "parl", size=10, valid_from=(2020,)
    )
    add_party_position(
        "Swing", PartyPositionType.INDEPENDENT, chamber=chamber, valid_from=(2020,)
    )
    world_simulation.valid_at = datetime(2022, 1, 1, tzinfo=UTC)
    world_simulation.save(update_fields=["valid_at"])

    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())
    swing_mps = [
        m for m in params["parliament"]["members"] if m["partyLabel"] == "Swing"
    ]
    swing_judges = [j for j in params["court"]["judges"] if j["partyLabel"] == "Swing"]

    assert swing_mps and all(m["partyPosition"] == "opposition" for m in swing_mps)
    assert swing_judges and all(
        j["partyPosition"] == "opposition" for j in swing_judges
    )


def test_resolve_still_resolves_executive_and_judiciary_without_legislative_kind(
    world_simulation, default_country
):
    InstitutionKind.objects.filter(
        country=default_country, branch=InstitutionBranch.LEGISLATIVE
    ).delete()

    params = _branch_map(SimulationSnapshotResolver(world_simulation).resolve())

    assert set(params) == {"cabinet", "court"}


def test_resolve_accepts_explicit_step_and_valid_at_overrides(
    world_simulation, default_country, make_institution, add_office_span, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    cab = make_institution(
        InstitutionBranch.EXECUTIVE, "override-cab", size=2, valid_from=(2020,)
    )
    pm = add_office_span(cab, "Override PM", is_head=True, valid_from=(2020,))

    params = _branch_map(
        SimulationSnapshotResolver(world_simulation).resolve(
            step_no=5, valid_at=dt(2022)
        )
    )

    assert pm.person.id in {m["id"] for m in params["cabinet"]["ministers"]}
