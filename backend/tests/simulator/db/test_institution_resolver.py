import pytest

from common.models import (
    CabinetPayload,
    ChamberPayload,
    CourtPayload,
    Institution,
    InstitutionBranch,
    InstitutionKind,
)
from simulator.db._resolvers import InstitutionResolver

pytestmark = pytest.mark.django_db


@pytest.fixture
def clean_institutions(default_country):
    Institution.objects.filter(kind__country=default_country).delete()


def test_resolves_active_institution_at_t(
    world_simulation, clean_institutions, make_institution, default_timeline, dt
):
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "old",
        size=5,
        valid_from=(2015,),
        valid_to=(2020,),
    )
    active = make_institution(
        InstitutionBranch.EXECUTIVE,
        "current",
        size=8,
        payload={"connectivity_degree": 2, "probability_for": 0.9},
        valid_from=(2020,),
        valid_to=(2025,),
        timelines=[default_timeline],
    )

    resolved = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.EXECUTIVE, dt(2022)
    )

    assert resolved.institution == active
    assert resolved.size == 8
    assert resolved.payload == CabinetPayload(
        connectivity_degree=2, probability_for=0.9
    )


def test_resolves_frameless_institution(
    world_simulation, clean_institutions, make_institution, dt
):
    frameless = make_institution(
        InstitutionBranch.JUDICIARY,
        "standing-court",
        size=7,
        payload={"probability_for": 0.8},
        framed=False,
    )

    resolved = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.JUDICIARY, dt(2022)
    )

    assert resolved.institution == frameless
    assert resolved.size == 7
    assert resolved.payload == CourtPayload(probability_for=0.8)


def test_falls_back_to_most_recent_past_institution(
    world_simulation, clean_institutions, make_institution, dt
):
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "older",
        size=5,
        valid_from=(2010,),
        valid_to=(2015,),
    )
    latest = make_institution(
        InstitutionBranch.EXECUTIVE,
        "latest",
        size=7,
        valid_from=(2016,),
        valid_to=(2020,),
    )

    resolved = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.EXECUTIVE, dt(2022)
    )

    assert resolved.institution == latest
    assert resolved.size == 7


def test_fills_none_payload_fields_from_settings(
    world_simulation, test_settings, clean_institutions, make_institution, dt
):
    make_institution(
        InstitutionBranch.LEGISLATIVE,
        "chamber",
        size=50,
        payload={"majority_probability_for": 0.8, "opposition_probability_for": None},
        valid_from=(2020,),
    )

    resolved = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.LEGISLATIVE, dt(2022)
    )

    assert resolved.payload == ChamberPayload(
        majority_probability_for=0.8,
        opposition_probability_for=test_settings.parliament_opposition_probability_for,
    )


def test_uses_settings_connectivity_when_payload_is_empty(
    world_simulation, test_settings, clean_institutions, make_institution, dt
):
    make_institution(
        InstitutionBranch.EXECUTIVE, "cab", size=6, payload={}, valid_from=(2020,)
    )

    resolved = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.EXECUTIVE, dt(2022)
    )

    assert resolved.payload == CabinetPayload(
        connectivity_degree=test_settings.government_connectivity_degree,
        probability_for=test_settings.government_probability_for,
    )


def test_falls_back_to_first_kind_when_no_institution_matches(
    world_simulation,
    default_country,
    test_settings,
    clean_institutions,
    make_institution,
    alternate_timeline,
    dt,
):
    second_kind = InstitutionKind.objects.create(
        country=default_country,
        branch=InstitutionBranch.EXECUTIVE,
        institution_name="extra-cab",
        size=20,
    )
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "other-tl",
        size=5,
        valid_from=(2020,),
        timelines=[alternate_timeline],
    )
    make_institution(
        InstitutionBranch.EXECUTIVE,
        "future",
        size=5,
        valid_from=(2030,),
        kind=second_kind,
    )

    resolved = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.EXECUTIVE, dt(2022)
    )

    assert resolved.institution is None
    assert resolved.size == 15
    assert resolved.payload == CabinetPayload(
        connectivity_degree=test_settings.government_connectivity_degree,
        probability_for=test_settings.government_probability_for,
    )


@pytest.mark.parametrize(
    "branch,expected_size,expected_payload",
    [
        (
            InstitutionBranch.LEGISLATIVE,
            100,
            lambda s: ChamberPayload(
                majority_probability_for=s.parliament_majority_probability_for,
                opposition_probability_for=s.parliament_opposition_probability_for,
            ),
        ),
        (
            InstitutionBranch.JUDICIARY,
            5,
            lambda s: CourtPayload(probability_for=s.court_probability_for),
        ),
    ],
)
def test_kind_fallback_builds_branch_payload(
    world_simulation,
    test_settings,
    clean_institutions,
    dt,
    branch,
    expected_size,
    expected_payload,
):
    resolved = InstitutionResolver(world_simulation).resolve(branch, dt(2022))

    assert resolved.institution is None
    assert resolved.size == expected_size
    assert resolved.payload == expected_payload(test_settings)


def test_raises_when_no_kind_exists(world_simulation, default_country, dt):
    InstitutionKind.objects.filter(country=default_country).delete()

    with pytest.raises(ValueError, match="executive"):
        InstitutionResolver(world_simulation).resolve(
            InstitutionBranch.EXECUTIVE, dt(2022)
        )


def test_rejects_unknown_branch(world_simulation, dt):
    with pytest.raises(ValueError):
        InstitutionResolver(world_simulation).resolve(
            "unknown", dt(2022)  # type: ignore[arg-type]
        )


def test_resolves_world_fixture_institutions(world_simulation, dt):
    gov = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.EXECUTIVE, dt(2022)
    )
    parl = InstitutionResolver(world_simulation).resolve(
        InstitutionBranch.LEGISLATIVE, dt(2022)
    )

    assert gov.institution.pk == 1
    assert parl.institution.pk == 2
