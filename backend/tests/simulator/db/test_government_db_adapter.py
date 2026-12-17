from unittest.mock import ANY, call, patch

import pytest

from common.models import (
    Institution,
    InstitutionBranch,
    InstitutionKind,
    PartyPosition,
    PartyPositionType,
    SubmodelType,
)
from simulator.db import GovernmentDbAdapter
from simulator.db._resolvers import AmbiguousResolutionError

pytestmark = pytest.mark.django_db


@pytest.fixture
def sut():
    return GovernmentDbAdapter()


@pytest.fixture
def executive_submodel_mock():
    with patch("simulator.db._adapter.Government") as mock:
        yield mock


@pytest.mark.parametrize(
    "submodel_type,aggrandisement_path,votes",
    [(SubmodelType.EXECUTIVE, "decree", {"-1": 1, "-2": 0, "101": 1})],
    indirect=True,
)
def test_init_submodel_with_expected_params_and_prev_votes(
    sut, world_simulation, previous_votes, executive_submodel_mock, dt
):
    sut.convert(world_simulation.id, step_no=2, valid_at=dt(2022))

    assert executive_submodel_mock.call_args_list == [
        call(
            pact=world_simulation.user_settings.legislative_path_probability,
            alpha=world_simulation.social_influence_susceptibility,
            gamma=world_simulation.office_retention_sensitivity,
            epsilon=world_simulation.user_settings.abstention_threshold,
            ministers=ANY,
            network=ANY,
            previous_votes=previous_votes,
        )
    ]


def test_init_submodel_without_prev_results(
    sut, world_simulation, executive_submodel_mock
):
    sut.convert(world_simulation.id)

    assert executive_submodel_mock.call_args_list == [
        call(
            pact=world_simulation.user_settings.legislative_path_probability,
            alpha=world_simulation.social_influence_susceptibility,
            gamma=world_simulation.office_retention_sensitivity,
            epsilon=world_simulation.user_settings.abstention_threshold,
            ministers=ANY,
            network=ANY,
            previous_votes={},
        )
    ]


def test_falls_back_to_institution_kind_and_settings_when_no_institution(
    sut, world_simulation, default_country, test_settings, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    test_settings.government_connectivity_degree = 2
    test_settings.save(update_fields=["government_connectivity_degree"])

    gov = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))

    assert [m.id for m in gov.ministers] == [-idx for idx in range(1, 16)]
    assert sum(m.is_pm for m in gov.ministers) == 1
    for m in gov.ministers:
        if not m.is_pm:
            assert 1 <= len(gov.network[m.id]) <= 2


def test_resolves_partial_office_spans_and_synthetic_ministers(
    sut, world_simulation, default_country, make_institution, add_office_span, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    cab = make_institution(
        InstitutionBranch.EXECUTIVE,
        "dyn-cab",
        size=4,
        payload={"connectivity_degree": 2, "probability_for": 1.0},
        valid_from=(2020,),
    )
    pm_span = add_office_span(cab, "PM", is_head=True, valid_from=(2020,))
    m_span = add_office_span(cab, "Fin", is_head=False, valid_from=(2020,))

    gov = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))

    by_id = {m.id: m for m in gov.ministers}
    assert set(by_id) == {pm_span.person.id, m_span.person.id, -1, -2}
    assert by_id[pm_span.person.id].is_pm is True
    assert all(m.belief.o_i == 1.0 for m in gov.ministers)


def test_raises_when_office_spans_exceed_size(
    sut, world_simulation, default_country, make_institution, add_office_span, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    cab = make_institution(
        InstitutionBranch.EXECUTIVE, "tiny", size=2, valid_from=(2020,)
    )
    add_office_span(cab, "A", valid_from=(2020,))
    add_office_span(cab, "B", valid_from=(2020,))
    add_office_span(cab, "C", valid_from=(2020,))

    with pytest.raises(AmbiguousResolutionError):
        sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))


def test_uses_majority_party_labels_and_falls_back_when_none(
    sut, world_simulation, default_country, make_institution, add_party_position, dt
):
    Institution.objects.filter(kind__country=default_country).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    chamber = make_institution(
        InstitutionBranch.LEGISLATIVE, "parl", size=10, valid_from=(2020,)
    )
    make_institution(InstitutionBranch.EXECUTIVE, "cab", size=3, valid_from=(2020,))
    add_party_position(
        "CoalitionA",
        PartyPositionType.MAJORITY,
        chamber=chamber,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    add_party_position(
        "OppB",
        PartyPositionType.OPPOSITION,
        chamber=chamber,
        valid_from=(2020,),
        valid_to=(2023,),
    )

    gov_2022 = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))
    assert {m.P_i for m in gov_2022.ministers} == {"CoalitionA"}


def test_falls_back_to_majority_label_when_only_opposition_exists(
    sut, world_simulation, default_country, make_institution, add_party_position, dt
):
    Institution.objects.filter(kind__country=default_country).delete()
    PartyPosition.objects.filter(party__country=default_country).delete()
    chamber = make_institution(
        InstitutionBranch.LEGISLATIVE, "parl", size=10, valid_from=(2020,)
    )
    make_institution(InstitutionBranch.EXECUTIVE, "cab", size=3, valid_from=(2020,))
    add_party_position(
        "OnlyOpp", PartyPositionType.OPPOSITION, chamber=chamber, valid_from=(2020,)
    )

    gov = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))

    assert {m.P_i for m in gov.ministers} == {"majority"}


def test_resolves_different_cabinets_as_valid_at_advances(
    sut, world_simulation, default_country, make_institution, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "first-cab",
        size=3,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "second-cab",
        size=5,
        valid_from=(2023,),
        valid_to=(2026,),
    )

    gov_early = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))
    gov_late = sut.convert(world_simulation.id, step_no=2, valid_at=dt(2024))

    assert len(gov_early.ministers) == 3
    assert len(gov_late.ministers) == 5


def test_defaults_valid_at_to_simulation_valid_at(
    sut, world_simulation, default_country, make_institution, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "early",
        size=4,
        valid_from=(2020,),
        valid_to=(2023,),
    )
    make_institution(InstitutionBranch.EXECUTIVE, "late", size=6, valid_from=(2023,))
    world_simulation.valid_at = dt(2021)
    world_simulation.save(update_fields=["valid_at"])

    gov = sut.convert(world_simulation.id, step_no=1)

    assert len(gov.ministers) == 4


def test_falls_back_when_no_legislative_kind_exists(
    sut, world_simulation, default_country, dt
):
    InstitutionKind.objects.filter(
        country=default_country, branch=InstitutionBranch.LEGISLATIVE
    ).delete()

    gov = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))

    assert {m.P_i for m in gov.ministers} == {"majority"}


def test_is_deterministic_across_repeated_conversions(sut, world_simulation, dt):
    gov_first = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))
    gov_second = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))

    assert [(m.id, m.belief.o_i, m.W) for m in gov_first.ministers] == [
        (m.id, m.belief.o_i, m.W) for m in gov_second.ministers
    ]
    assert gov_first.network == gov_second.network


def test_ignores_non_voting_and_non_full_office_spans(
    sut, world_simulation, default_country, make_institution, add_office_span, dt
):
    Institution.objects.filter(
        kind__country=default_country, kind__branch=InstitutionBranch.EXECUTIVE
    ).delete()
    cab = make_institution(
        InstitutionBranch.EXECUTIVE, "filtered-cab", size=2, valid_from=(2020,)
    )
    pm = add_office_span(cab, "PM", is_head=True, valid_from=(2020,))
    add_office_span(cab, "Sec1", can_vote=False, valid_from=(2020,))
    add_office_span(
        cab, "Sec2", can_vote=False, is_full_member=False, valid_from=(2020,)
    )

    gov = sut.convert(world_simulation.id, step_no=1, valid_at=dt(2022))

    assert {m.id for m in gov.ministers} == {pm.person.id, -1}
