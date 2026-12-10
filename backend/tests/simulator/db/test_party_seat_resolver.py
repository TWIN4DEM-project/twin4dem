import pytest

from common.models import (
    Institution,
    InstitutionBranch,
    Party,
    PartyPosition,
    PartyPositionTimeFrame,
    PartyPositionType,
)
from simulator.db._resolvers import PartySeatResolver, SeatAssignment

pytestmark = pytest.mark.django_db


@pytest.fixture
def chamber(make_institution) -> Institution:
    return make_institution(InstitutionBranch.LEGISLATIVE, "test-parl", size=10)


@pytest.fixture
def clean_positions(default_country):
    PartyPosition.objects.filter(party__country=default_country).delete()


@pytest.fixture
def add_party_position(default_country, dt):
    def _(
        label: str,
        position: PartyPositionType,
        *,
        chamber: Institution | None = None,
        valid_from=None,
        valid_to=None,
        timelines=(),
        framed: bool = True,
        party: Party | None = None,
    ) -> PartyPosition:
        target_party = (
            party
            or Party.objects.get_or_create(country=default_country, label=label)[0]
        )
        pos = PartyPosition.objects.create(
            party=target_party, chamber=chamber, position=position
        )
        if framed:
            frame = PartyPositionTimeFrame.objects.create_for(
                pos,
                valid_from=dt(*valid_from) if valid_from else None,
                valid_to=dt(*valid_to) if valid_to else None,
            )
            frame.timelines.set(timelines)
        return pos

    return _


def test_splits_seats_across_parties_and_maps_independent(
    world_simulation, chamber, add_party_position, dt
):
    add_party_position(
        "Alpha", PartyPositionType.MAJORITY, chamber=chamber, valid_from=(2020,)
    )
    add_party_position(
        "Beta", PartyPositionType.MAJORITY, chamber=chamber, valid_from=(2020,)
    )
    add_party_position(
        "Gamma", PartyPositionType.OPPOSITION, chamber=chamber, valid_from=(2020,)
    )
    add_party_position(
        "Ind", PartyPositionType.INDEPENDENT, chamber=chamber, valid_from=(2020,)
    )

    seats = PartySeatResolver(world_simulation).resolve(10, chamber, dt(2022))

    assert seats == [
        SeatAssignment("Alpha", PartyPositionType.MAJORITY, 3),
        SeatAssignment("Beta", PartyPositionType.MAJORITY, 2),
        SeatAssignment("Gamma", PartyPositionType.OPPOSITION, 3),
        SeatAssignment("Ind", PartyPositionType.OPPOSITION, 2),
    ]


def test_uses_latest_position_per_party_without_duplicates(
    world_simulation, default_country, chamber, add_party_position, dt
):
    shifter = Party.objects.create(country=default_country, label="Shifter")
    add_party_position(
        "Shifter",
        PartyPositionType.OPPOSITION,
        chamber=chamber,
        party=shifter,
        valid_from=(2018,),
        valid_to=(2021,),
    )
    add_party_position(
        "Shifter",
        PartyPositionType.MAJORITY,
        chamber=chamber,
        party=shifter,
        valid_from=(2021,),
        valid_to=(2025,),
    )

    seats = PartySeatResolver(world_simulation).resolve(10, chamber, dt(2022))

    assert seats == [
        SeatAssignment("Shifter", PartyPositionType.MAJORITY, 5),
        SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5),
    ]


def test_executive_assigns_all_seats_to_majority_parties(
    world_simulation, chamber, add_party_position, dt
):
    add_party_position(
        "Maj1", PartyPositionType.MAJORITY, chamber=chamber, valid_from=(2020,)
    )
    add_party_position(
        "Maj2", PartyPositionType.MAJORITY, chamber=chamber, valid_from=(2020,)
    )
    add_party_position(
        "Opp1", PartyPositionType.OPPOSITION, chamber=chamber, valid_from=(2020,)
    )

    seats = PartySeatResolver(world_simulation).resolve(
        5, chamber, dt(2022), branch=InstitutionBranch.EXECUTIVE
    )

    assert seats == [
        SeatAssignment("Maj1", PartyPositionType.MAJORITY, 3),
        SeatAssignment("Maj2", PartyPositionType.MAJORITY, 2),
    ]


def test_executive_falls_back_when_no_majority_party(
    world_simulation, chamber, add_party_position, dt
):
    add_party_position(
        "Opp1", PartyPositionType.OPPOSITION, chamber=chamber, valid_from=(2020,)
    )

    seats = PartySeatResolver(world_simulation).resolve(
        5, chamber, dt(2022), branch=InstitutionBranch.EXECUTIVE
    )

    assert seats == [SeatAssignment("majority", PartyPositionType.MAJORITY, 5)]


def test_falls_back_when_no_positions_exist(world_simulation, chamber, dt):
    seats = PartySeatResolver(world_simulation).resolve(10, chamber, dt(2022))

    assert seats == [
        SeatAssignment("majority", PartyPositionType.MAJORITY, 5),
        SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5),
    ]


def test_ignores_positions_on_other_chamber(
    world_simulation, make_institution, chamber, add_party_position, dt
):
    other_chamber = make_institution(
        InstitutionBranch.LEGISLATIVE,
        "old-parl",
        size=10,
        valid_from=(2010,),
        valid_to=(2019,),
    )
    add_party_position(
        "OldParty",
        PartyPositionType.MAJORITY,
        chamber=other_chamber,
        valid_from=(2010,),
    )

    seats = PartySeatResolver(world_simulation).resolve(10, chamber, dt(2022))

    assert seats == [
        SeatAssignment("majority", PartyPositionType.MAJORITY, 5),
        SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5),
    ]


def test_falls_back_to_country_wide_positions(
    world_simulation, chamber, add_party_position, dt
):
    add_party_position(
        "NationalMaj", PartyPositionType.MAJORITY, chamber=None, framed=False
    )

    seats = PartySeatResolver(world_simulation).resolve(10, chamber, dt(2022))

    assert seats == [
        SeatAssignment("NationalMaj", PartyPositionType.MAJORITY, 5),
        SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5),
    ]


def test_resolves_country_wide_when_chamber_is_none(
    world_simulation, clean_positions, chamber, add_party_position, dt
):
    add_party_position(
        "CountryMaj", PartyPositionType.MAJORITY, chamber=chamber, framed=False
    )

    seats = PartySeatResolver(world_simulation).resolve(10, None, dt(2022))

    assert seats == [
        SeatAssignment("CountryMaj", PartyPositionType.MAJORITY, 5),
        SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5),
    ]


def test_excludes_other_timeline_and_future_positions(
    world_simulation, chamber, add_party_position, alternate_timeline, dt
):
    add_party_position(
        "Future", PartyPositionType.MAJORITY, chamber=chamber, valid_from=(2030,)
    )
    add_party_position(
        "OtherTL",
        PartyPositionType.OPPOSITION,
        chamber=chamber,
        valid_from=(2020,),
        timelines=[alternate_timeline],
    )

    seats = PartySeatResolver(world_simulation).resolve(10, chamber, dt(2022))

    assert seats == [
        SeatAssignment("majority", PartyPositionType.MAJORITY, 5),
        SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5),
    ]


def test_caps_parties_when_size_is_smaller_than_party_count(
    world_simulation, make_institution, add_party_position, dt
):
    small_chamber = make_institution(
        InstitutionBranch.LEGISLATIVE, "small-parl", size=3
    )
    for label in ("M1", "M2", "M3", "M4"):
        add_party_position(
            label, PartyPositionType.MAJORITY, chamber=small_chamber, framed=False
        )
    for label in ("O1", "O2", "O3"):
        add_party_position(
            label, PartyPositionType.OPPOSITION, chamber=small_chamber, framed=False
        )

    seats = PartySeatResolver(world_simulation).resolve(3, small_chamber, dt(2022))

    assert sum(s.seats for s in seats) == 3
    assert all(s.seats >= 1 for s in seats)
    assert len(seats) == 3


@pytest.mark.parametrize(
    "proportion,expected",
    [
        (0.0, [SeatAssignment("opposition", PartyPositionType.OPPOSITION, 5)]),
        (1.0, [SeatAssignment("majority", PartyPositionType.MAJORITY, 5)]),
    ],
)
def test_handles_extreme_majority_proportions(
    world_simulation, clean_positions, test_settings, dt, proportion, expected
):
    test_settings.parliament_majority_proportion = proportion
    test_settings.save(update_fields=["parliament_majority_proportion"])

    assert PartySeatResolver(world_simulation).resolve(5, None, dt(2022)) == expected


def test_returns_empty_for_non_positive_size(world_simulation, dt):
    assert PartySeatResolver(world_simulation).resolve(0, None, dt(2022)) == []


def test_resolves_world_fixture_party_seats(
    world_simulation, majority_party, opposition_party, dt
):
    parl = Institution.objects.get(pk=2)

    seats = PartySeatResolver(world_simulation).resolve(parl.size, parl, dt(2022))

    assert seats == [
        SeatAssignment(majority_party.label, PartyPositionType.MAJORITY, 51),
        SeatAssignment(opposition_party.label, PartyPositionType.OPPOSITION, 49),
    ]
