from datetime import UTC, datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.exceptions import NotAuthenticated, PermissionDenied

from common.models import (
    Country,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    Party,
    PartyPosition,
    PartyPositionType,
    Simulation,
    PartyPositionTimeFrame,
    VirtualTimeline,
)

pytestmark = pytest.mark.django_db


def list_url() -> str:
    return reverse("party-list")


def detail_url(pk: int) -> str:
    return reverse("party-detail", args=[pk])


def post(client, data):
    return client.post(list_url(), data, content_type="application/json")


def put(client, pk: int, data):
    return client.put(detail_url(pk), data, content_type="application/json")


def at(year: int) -> datetime:
    """The start of `year`, as stored in a time frame."""
    return datetime(year, 1, 1, tzinfo=UTC)


def dt(year: int) -> str:
    """The start of `year`, as sent to the API."""
    return at(year).isoformat().replace("+00:00", "Z")


def position_body(position: str = PartyPositionType.MAJORITY, **fields) -> dict:
    """A nested position, frameless when no time frame is given."""
    return {"position": position, **fields}


def frames_of(position: PartyPosition) -> list[tuple]:
    return list(
        PartyPositionTimeFrame.objects.of(position).values_list(
            "valid_from", "valid_to"
        )
    )


def overlap(position: str, interval: str) -> dict:
    """The error of a time frame overlapping a `position` of PSD."""
    return {
        "non_field_errors": [
            f"Overlaps with 'PSD' ({position}) {interval} on all timelines."
        ]
    }


def party_json(
    pk: int,
    country: int,
    label: str,
    latest: str | None = None,
    active: str | None = None,
    chamber: int | None = 2,
    timeline: int | str = "*",
) -> dict:
    """A party as returned by the API, with positions in a single chamber."""
    return {
        "id": pk,
        "country": country,
        "label": label,
        "latestPositions": (
            [{"timeline": timeline, "chamber": chamber, "position": latest}]
            if latest
            else []
        ),
        "activePositions": (
            [{"timeline": timeline, "chamber": chamber, "position": active}]
            if active
            else []
        ),
    }


def framed_position(
    party: Party,
    position: PartyPositionType,
    chamber: Institution,
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
) -> PartyPosition:
    """A validated position with a single time frame, on all timelines."""
    party_position = PartyPosition(party=party, chamber=chamber, position=position)
    party_position.full_clean()
    party_position.save()
    PartyPositionTimeFrame.objects.occupy(party_position, valid_from, valid_to)
    return party_position


def position_on(
    party: Party,
    position: PartyPositionType,
    chamber: Institution,
    *timelines: VirtualTimeline,
) -> PartyPosition:
    """A validated position from 2020 on, restricted to the given timelines."""
    party_position = PartyPosition(party=party, chamber=chamber, position=position)
    party_position.full_clean()
    party_position.save()
    PartyPositionTimeFrame.objects.occupy(party_position, at(2020), None, timelines)
    return party_position


@pytest.fixture
def majority_party() -> Party:
    """The Testland party labelled 'majority', frameless in the parliament."""
    return Party.objects.get(pk=1)


@pytest.fixture
def parliament() -> Institution:
    """Testland's chamber, holding the frameless positions of its parties."""
    return Institution.objects.get(pk=2)


@pytest.fixture
def government() -> Institution:
    """Testland's executive institution."""
    return Institution.objects.get(pk=1)


@pytest.fixture
def foreign_chamber(test_settings) -> Institution:
    """A chamber of another country in the same settings as Testland."""
    otherland = Country.objects.create(user_settings=test_settings, name="Otherland")
    kind = InstitutionKind.objects.create(
        country=otherland,
        branch=InstitutionBranch.LEGISLATIVE,
        institution_name="parliament",
        size=50,
    )
    return Institution.objects.create(kind=kind, label="Otherland parliament", size=50)


@pytest.fixture
def default_timeline(test_settings) -> VirtualTimeline:
    return test_settings.timelines.get(label=VirtualTimeline.DEFAULT_LABEL)


@pytest.fixture
def other_timeline(test_settings) -> VirtualTimeline:
    return VirtualTimeline.objects.create(user_settings=test_settings, label="other")


@pytest.fixture
def psd() -> Party:
    """A Testland party without positions."""
    return Party.objects.create(country_id=1, label="PSD")


@pytest.fixture
def user_party(test_user_country) -> Party:
    return Party.objects.create(country=test_user_country, label="Userland party")


# AC2: list, get and head


def test_list_success(admin_client):
    response = admin_client.get(list_url())

    assert response.status_code == 200
    assert response.json() == [
        party_json(1, 1, "majority", latest="majority", active="majority"),
        party_json(2, 1, "opposition", latest="opposition", active="opposition"),
    ]


def test_get_by_id_success(admin_client, majority_party):
    response = admin_client.get(detail_url(majority_party.id))

    assert response.status_code == 200
    assert response.json() == party_json(
        1, 1, "majority", latest="majority", active="majority"
    )


def test_get_party_without_positions(admin_client, psd):
    response = admin_client.get(detail_url(psd.id))

    assert response.status_code == 200
    assert response.json() == party_json(psd.id, 1, "PSD")


def test_get_shows_the_active_and_the_planned_position(admin_client, psd, parliament):
    framed_position(psd, PartyPositionType.MAJORITY, parliament, at(2020), at(2099))
    framed_position(psd, PartyPositionType.OPPOSITION, parliament, at(2099))

    response = admin_client.get(detail_url(psd.id))

    assert response.json() == party_json(
        psd.id, 1, "PSD", latest="opposition", active="majority"
    )


def test_get_shows_no_active_position_once_all_have_ended(
    admin_client, psd, parliament
):
    framed_position(psd, PartyPositionType.MAJORITY, parliament, at(2016), at(2020))

    response = admin_client.get(detail_url(psd.id))

    assert response.json() == party_json(psd.id, 1, "PSD", latest="majority")


def test_list_shows_the_positions_of_each_party(admin_client, psd, parliament):
    framed_position(psd, PartyPositionType.OPPOSITION, parliament, at(2099))

    response = admin_client.get(list_url())

    assert response.json()[2] == party_json(psd.id, 1, "PSD", latest="opposition")


@pytest.mark.parametrize(
    "filters, listed",
    [
        ({}, 6),
        ({"activePosition": "majority"}, 5),
        ({"activePosition": "majority", "timeline": "alternate"}, 5),
    ],
)
def test_list_queries_are_flat_and_do_not_grow_with_the_parties(
    admin_client, parliament, alternate_timeline, filters, listed
):
    if "timeline" in filters:
        filters = {**filters, "timeline": alternate_timeline.id}
    with CaptureQueriesContext(connection) as two_parties:
        admin_client.get(list_url(), filters)
    for i in range(4):
        party = Party.objects.create(country_id=1, label=f"party {i}")
        framed_position(
            party, PartyPositionType.MAJORITY, parliament, at(2020), at(2099)
        )

    with CaptureQueriesContext(connection) as six_parties:
        response = admin_client.get(list_url(), filters)

    assert len(response.json()) == listed
    assert len(six_parties) == len(two_parties)


def test_list_filtered_by_country(admin_client, user_party):
    response = admin_client.get(list_url(), {"country": user_party.country_id})

    assert response.status_code == 200
    assert [p["id"] for p in response.json()] == [user_party.id]


def test_list_filtered_by_unknown_country_empty(admin_client):
    response = admin_client.get(list_url(), {"country": 0})

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "position, labels",
    [
        ("majority", ["majority", "PSD"]),
        ("opposition", ["opposition"]),
        ("independent", []),
    ],
)
def test_list_filtered_by_active_position(
    admin_client, psd, parliament, position, labels
):
    # PSD is majority now and plans to be in opposition: only the former counts
    framed_position(psd, PartyPositionType.MAJORITY, parliament, at(2020), at(2099))
    framed_position(psd, PartyPositionType.OPPOSITION, parliament, at(2099))

    response = admin_client.get(list_url(), {"activePosition": position})

    assert response.status_code == 200
    assert [p["label"] for p in response.json()] == labels


def test_list_filtered_by_active_position_skips_parties_without_one(
    admin_client, psd, parliament
):
    ended = Party.objects.create(country_id=1, label="ended")
    framed_position(ended, PartyPositionType.MAJORITY, parliament, at(2016), at(2020))

    response = admin_client.get(list_url(), {"activePosition": "majority"})

    assert response.status_code == 200
    assert [p["id"] for p in response.json()] == [1]


def test_list_filtered_by_country_and_active_position(
    admin_client, user_party, test_user_country
):
    response = admin_client.get(
        list_url(), {"country": test_user_country.id, "activePosition": "majority"}
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "filters, errors",
    [
        ({"country": "Testland"}, {"country": ["A valid integer is required."]}),
        (
            {"activePosition": "leader"},
            {"active_position": ['"leader" is not a valid choice.']},
        ),
        (
            {"timeline": 9999},
            {"timeline": ['Invalid pk "9999" - object does not exist.']},
        ),
    ],
)
def test_list_invalid_filter_400(admin_client, filters, errors):
    response = admin_client.get(list_url(), filters)

    assert response.status_code == 400
    assert response.json() == errors


def test_get_by_id_ignores_filters(admin_client, majority_party):
    response = admin_client.get(
        detail_url(majority_party.id), {"activePosition": "opposition"}
    )

    assert response.status_code == 200
    assert response.json()["activePositions"] == [
        {"timeline": "*", "chamber": 2, "position": "majority"}
    ]


# positions per chamber


@pytest.fixture
def senate(make_senate) -> Institution:
    return make_senate("Senate")


def test_get_reports_the_positions_of_each_chamber(
    admin_client, psd, parliament, senate
):
    # majority in one chamber and opposition in the other, at the same time
    framed_position(psd, PartyPositionType.MAJORITY, senate, at(2020))
    framed_position(psd, PartyPositionType.OPPOSITION, parliament, at(2020))

    response = admin_client.get(detail_url(psd.id))

    both = [
        {"timeline": "*", "chamber": parliament.id, "position": "opposition"},
        {"timeline": "*", "chamber": senate.id, "position": "majority"},
    ]
    assert response.json() == {
        "id": psd.id,
        "country": 1,
        "label": "PSD",
        "latestPositions": both,
        "activePositions": both,
    }


@pytest.mark.parametrize(
    "position, labels",
    [("majority", ["majority", "PSD"]), ("opposition", ["opposition", "PSD"])],
)
def test_list_filtered_by_a_position_held_in_one_of_the_chambers(
    admin_client, psd, parliament, senate, position, labels
):
    framed_position(psd, PartyPositionType.MAJORITY, senate, at(2020))
    framed_position(psd, PartyPositionType.OPPOSITION, parliament, at(2020))

    response = admin_client.get(list_url(), {"activePosition": position})

    assert [p["label"] for p in response.json()] == labels


# positions on a timeline: ?timeline, or the default timeline


def test_get_reports_the_position_on_the_requested_timeline(
    admin_client, psd, parliament, alternate_timeline, other_timeline
):
    # two experiments on the same party and chamber at the same time
    position_on(psd, PartyPositionType.MAJORITY, parliament, alternate_timeline)
    position_on(psd, PartyPositionType.OPPOSITION, parliament, other_timeline)

    def get_on(**params) -> dict:
        response = admin_client.get(detail_url(psd.id), params)
        assert response.status_code == 200
        return response.json()

    all_timelines = {
        "id": psd.id,
        "country": 1,
        "label": "PSD",
        "latestPositions": [
            {"timeline": alternate_timeline.id, "chamber": 2, "position": "majority"},
            {"timeline": other_timeline.id, "chamber": 2, "position": "opposition"},
        ],
        "activePositions": [
            {"timeline": alternate_timeline.id, "chamber": 2, "position": "majority"},
            {"timeline": other_timeline.id, "chamber": 2, "position": "opposition"},
        ],
    }
    assert get_on() == all_timelines
    assert get_on(timeline=alternate_timeline.id) == party_json(
        psd.id,
        1,
        "PSD",
        latest="majority",
        active="majority",
        timeline=alternate_timeline.id,
    )
    assert get_on(timeline=other_timeline.id) == party_json(
        psd.id,
        1,
        "PSD",
        latest="opposition",
        active="opposition",
        timeline=other_timeline.id,
    )


def test_list_reports_the_positions_on_the_requested_timeline(
    admin_client, psd, parliament, alternate_timeline
):
    position_on(psd, PartyPositionType.OPPOSITION, parliament, alternate_timeline)

    default = admin_client.get(list_url())
    alternate = admin_client.get(list_url(), {"timeline": alternate_timeline.id})

    assert default.json()[2] == party_json(
        psd.id,
        1,
        "PSD",
        latest="opposition",
        active="opposition",
        timeline=alternate_timeline.id,
    )
    assert alternate.json()[2] == party_json(
        psd.id,
        1,
        "PSD",
        latest="opposition",
        active="opposition",
        timeline=alternate_timeline.id,
    )


def test_list_filtered_by_active_position_on_a_timeline(
    admin_client, psd, parliament, alternate_timeline
):
    position_on(psd, PartyPositionType.MAJORITY, parliament, alternate_timeline)

    default = admin_client.get(list_url(), {"activePosition": "majority"})
    alternate = admin_client.get(
        list_url(), {"activePosition": "majority", "timeline": alternate_timeline.id}
    )

    assert [p["label"] for p in default.json()] == ["majority", "PSD"]
    assert [p["label"] for p in alternate.json()] == ["majority", "PSD"]


def test_list_on_a_timeline_shows_the_parties_of_its_global_context(
    admin_client, default_timeline, user_party, test_user_settings
):
    user_timeline = test_user_settings.timelines.get(
        label=VirtualTimeline.DEFAULT_LABEL
    )

    own = admin_client.get(list_url(), {"timeline": default_timeline.id})
    users = admin_client.get(list_url(), {"timeline": user_timeline.id})

    assert [p["id"] for p in own.json()] == [1, 2]
    assert [p["id"] for p in users.json()] == [user_party.id]


def test_get_on_a_timeline_of_another_global_context_404(
    admin_client, default_timeline, user_party
):
    response = admin_client.get(
        detail_url(user_party.id), {"timeline": default_timeline.id}
    )

    assert response.status_code == 404


def test_get_on_an_unknown_timeline_400(admin_client, majority_party):
    response = admin_client.get(detail_url(majority_party.id), {"timeline": 9999})

    assert response.status_code == 400
    assert response.json() == {
        "timeline": ['Invalid pk "9999" - object does not exist.']
    }


def test_head_success_without_body(admin_client, majority_party):
    response = admin_client.head(detail_url(majority_party.id))

    assert response.status_code == 200
    assert response.content == b""


@pytest.mark.parametrize("method", ["get", "head", "put", "delete"])
def test_missing_party_404(admin_client, method):
    response = getattr(admin_client, method)(detail_url(0))

    assert response.status_code == 404


# AC3: create, update and delete


def test_create_success(admin_client):
    response = post(admin_client, {"country": 1, "label": "PNL"})

    assert response.status_code == 201
    party = Party.objects.get(label="PNL")
    assert party.country_id == 1
    assert response.json() == party_json(party.id, 1, "PNL")


def test_create_without_data_400(admin_client):
    response = post(admin_client, {})

    assert response.status_code == 400
    assert response.json() == {
        "country": ["This field is required."],
        "label": ["This field is required."],
    }


def test_create_duplicate_label_400(admin_client, majority_party):
    response = post(admin_client, {"country": 1, "label": "majority"})

    assert response.status_code == 400
    assert response.json() == {
        "non_field_errors": ["A party with this label already exists in this country."]
    }
    assert Party.objects.filter(label="majority").count() == 1


def test_create_same_label_in_other_country_success(admin_client, test_user_country):
    response = post(
        admin_client, {"country": test_user_country.id, "label": "majority"}
    )

    assert response.status_code == 201
    assert Party.objects.filter(label="majority").count() == 2


def test_create_batch_400(admin_client):
    response = post(admin_client, [{"country": 1, "label": "PNL"}])

    assert response.status_code == 400
    assert response.json() == {
        "non_field_errors": ["Invalid data. Expected a dictionary, but got list."]
    }
    assert not Party.objects.filter(label="PNL").exists()


def test_create_with_positions_success(admin_client, parliament):
    response = post(
        admin_client,
        {
            "country": 1,
            "label": "PSD",
            "positions": [
                position_body(
                    chamber=parliament.id, validFrom=dt(2020), validTo=dt(2099)
                ),
                position_body("opposition", chamber=parliament.id, validFrom=dt(2099)),
            ],
        },
    )

    assert response.status_code == 201
    party = Party.objects.get(label="PSD")
    assert response.json() == party_json(
        party.id, 1, "PSD", latest="opposition", active="majority"
    )
    majority, opposition = party.positions.order_by("id")
    assert (majority.position, majority.chamber) == ("majority", parliament)
    assert frames_of(majority) == [(at(2020), at(2099))]
    assert (opposition.position, opposition.chamber) == ("opposition", parliament)
    assert frames_of(opposition) == [(at(2099), None)]


def test_create_with_position_on_a_timeline(
    admin_client, default_timeline, alternate_timeline
):
    response = post(
        admin_client,
        {
            "country": 1,
            "label": "PSD",
            "positions": [
                position_body(timeline=alternate_timeline.id, validFrom=dt(2020))
            ],
        },
    )

    assert response.status_code == 201
    party = Party.objects.get(label="PSD")
    position = party.positions.get()
    assert not position.is_active(default_timeline, at(2021))
    assert position.is_active(alternate_timeline, at(2021))
    # the API agrees: the position shows on all timelines, or on the one asked for
    on_default = admin_client.get(detail_url(party.id))
    assert on_default.json()["activePositions"] == [
        {"timeline": alternate_timeline.id, "chamber": "*", "position": "majority"}
    ]
    on_alternate = admin_client.get(
        detail_url(party.id), {"timeline": alternate_timeline.id}
    )
    assert on_alternate.json()["activePositions"] == [
        {"timeline": alternate_timeline.id, "chamber": "*", "position": "majority"}
    ]


def test_create_with_empty_positions_success(admin_client):
    response = post(admin_client, {"country": 1, "label": "PSD", "positions": []})

    assert response.status_code == 201
    assert not Party.objects.get(label="PSD").positions.exists()


def test_create_with_invalid_position_400_creates_nothing(admin_client):
    response = post(
        admin_client,
        {
            "country": 1,
            "label": "PSD",
            "positions": [position_body(), position_body("leader")],
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "positions": [{}, {"position": ['"leader" is not a valid choice.']}]
    }
    assert not Party.objects.filter(label="PSD").exists()


def test_create_with_overlapping_positions_400_creates_nothing(admin_client):
    response = post(
        admin_client,
        {
            "country": 1,
            "label": "PSD",
            "positions": [
                position_body(validFrom=dt(2020)),
                position_body("opposition", validFrom=dt(2024)),
            ],
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "positions": [{}, overlap("majority", "[2020-01-01 00:00:00+00:00, +inf)")]
    }
    assert not Party.objects.filter(label="PSD").exists()
    assert not PartyPosition.objects.filter(party__label="PSD").exists()
    assert not PartyPositionTimeFrame.objects.exists()


@pytest.mark.parametrize(
    "institution, message",
    [
        ("government", "Party positions can only be held in a chamber."),
        ("foreign_chamber", "The chamber must belong to the party's country."),
    ],
)
def test_create_with_position_outside_the_party_chambers_400(
    request, admin_client, institution, message
):
    chamber = request.getfixturevalue(institution)

    response = post(
        admin_client,
        {
            "country": 1,
            "label": "PSD",
            "positions": [position_body(chamber=chamber.id)],
        },
    )

    assert response.status_code == 400
    assert response.json() == {"positions": [{"chamber": [message]}]}
    assert not Party.objects.filter(label="PSD").exists()


def test_create_with_time_frame_ending_before_start_400(admin_client):
    response = post(
        admin_client,
        {
            "country": 1,
            "label": "PSD",
            "positions": [position_body(validFrom=dt(2024), validTo=dt(2020))],
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "positions": [{"valid_to": ["The time frame must end after it starts."]}]
    }
    assert not Party.objects.filter(label="PSD").exists()


def test_update_label_success(admin_client, majority_party):
    response = put(admin_client, majority_party.id, {"country": 1, "label": "PSD"})

    assert response.status_code == 200
    assert response.json() == party_json(
        1, 1, "PSD", latest="majority", active="majority"
    )
    majority_party.refresh_from_db()
    assert majority_party.label == "PSD"


def test_update_with_the_same_label_success(admin_client, majority_party):
    response = put(admin_client, majority_party.id, {"country": 1, "label": "majority"})

    assert response.status_code == 200


def test_update_without_data_400(admin_client, majority_party):
    response = put(admin_client, majority_party.id, {})

    assert response.status_code == 400
    assert response.json() == {
        "country": ["This field is required."],
        "label": ["This field is required."],
    }


def test_update_move_to_other_country_400(
    admin_client, majority_party, test_user_country
):
    response = put(
        admin_client,
        majority_party.id,
        {"country": test_user_country.id, "label": "majority"},
    )

    assert response.status_code == 400
    assert response.json() == {
        "country": ["A party cannot be moved to another country."]
    }
    majority_party.refresh_from_db()
    assert majority_party.country_id == 1


def test_update_to_duplicate_label_400(admin_client, majority_party):
    response = put(
        admin_client, majority_party.id, {"country": 1, "label": "opposition"}
    )

    assert response.status_code == 400
    assert response.json() == {
        "non_field_errors": ["A party with this label already exists in this country."]
    }
    majority_party.refresh_from_db()
    assert majority_party.label == "majority"


def test_update_with_positions_400(admin_client, majority_party):
    response = put(
        admin_client,
        majority_party.id,
        {"country": 1, "label": "majority", "positions": []},
    )

    assert response.status_code == 400
    assert response.json() == {
        "positions": ["Positions can only be created together with their party."]
    }


def test_patch_not_allowed(admin_client, majority_party):
    response = admin_client.patch(
        detail_url(majority_party.id),
        {"label": "PSD"},
        content_type="application/json",
    )

    assert response.status_code == 405


def test_delete_deletes_positions_and_time_frames(admin_client, psd, parliament):
    position = framed_position(psd, PartyPositionType.MAJORITY, parliament, at(2020))

    response = admin_client.delete(detail_url(psd.id))

    assert response.status_code == 204
    assert response.content == b""
    assert not Party.objects.filter(pk=psd.pk).exists()
    assert not PartyPosition.objects.filter(pk=position.pk).exists()
    assert not PartyPositionTimeFrame.objects.of(position).exists()


@pytest.mark.parametrize(
    "simulation, agents",
    [
        ("judiciary_log_simulation", "ministers"),
        ("legislative_log_simulation", "mps"),
        ("judiciary_log_simulation", "judges"),
    ],
)
@pytest.mark.parametrize("status", Simulation.Status.values)
def test_delete_party_with_agents_in_simulations_409(
    request, admin_client, majority_party, simulation, agents, status
):
    simulation = request.getfixturevalue(simulation)
    Simulation.objects.filter(pk=simulation.pk).update(status=status)
    for other in {"ministers", "mps", "judges"} - {agents}:
        getattr(majority_party, other).all().delete()
    assert getattr(majority_party, agents).exists()

    response = admin_client.delete(detail_url(majority_party.id))

    assert response.status_code == 409
    assert response.json() == {
        "detail": "The party has agents in simulations and cannot be deleted."
    }
    assert Party.objects.filter(pk=majority_party.pk).exists()
    assert majority_party.positions.exists()


@pytest.mark.parametrize(
    "method, on_detail",
    [
        ("get", False),
        ("post", False),
        ("get", True),
        ("head", True),
        ("put", True),
        ("delete", True),
    ],
)
def test_anonymous_forbidden(client, majority_party, method, on_detail):
    url = detail_url(majority_party.id) if on_detail else list_url()

    response = getattr(client, method)(url)

    assert response.status_code == 403
    assert Party.objects.filter(pk=majority_party.pk).exists()


def test_list_anonymous_forbidden_message(client):
    response = client.get(list_url())

    assert response.json() == {"detail": str(NotAuthenticated.default_detail)}


def test_list_without_permissions_shows_own_parties(user_client, user_party):
    response = user_client.get(list_url())

    assert response.status_code == 200
    assert response.json() == [
        party_json(user_party.id, user_party.country_id, "Userland party")
    ]


def test_list_on_other_users_timeline_400(user_client, user_party, default_timeline):
    response = user_client.get(list_url(), {"timeline": default_timeline.id})

    assert response.status_code == 400
    assert response.json() == {
        "timeline": [f'Invalid pk "{default_timeline.id}" - object does not exist.']
    }


def test_get_on_own_timeline_success(user_client, user_party, test_user_settings):
    timeline = test_user_settings.timelines.get(label=VirtualTimeline.DEFAULT_LABEL)

    response = user_client.get(detail_url(user_party.id), {"timeline": timeline.id})

    assert response.status_code == 200


def test_list_filtered_by_other_users_country_empty(user_client, user_party):
    response = user_client.get(list_url(), {"country": 1})

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_by_id_without_permissions_success(user_client, user_party, method):
    response = getattr(user_client, method)(detail_url(user_party.id))

    assert response.status_code == 200


def test_create_without_permissions_forbidden(user_client, test_user_country):
    response = post(user_client, {"country": test_user_country.id, "label": "PNL"})

    assert response.status_code == 403
    assert response.json() == {"detail": str(PermissionDenied.default_detail)}
    assert not Party.objects.filter(label="PNL").exists()


def test_update_without_permissions_forbidden(user_client, user_party):
    response = put(
        user_client, user_party.id, {"country": user_party.country_id, "label": "PNL"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": str(PermissionDenied.default_detail)}
    user_party.refresh_from_db()
    assert user_party.label == "Userland party"


def test_delete_without_permissions_forbidden(user_client, user_party):
    response = user_client.delete(detail_url(user_party.id))

    assert response.status_code == 403
    assert response.json() == {"detail": str(PermissionDenied.default_detail)}
    assert Party.objects.filter(pk=user_party.pk).exists()


@pytest.mark.parametrize("user_client", [["add_party"]], indirect=True)
def test_create_with_add_permission_success(user_client, test_user_country):
    response = post(user_client, {"country": test_user_country.id, "label": "PNL"})

    assert response.status_code == 201
    assert test_user_country.parties.get().label == "PNL"


@pytest.mark.parametrize("user_client", [["add_party"]], indirect=True)
def test_create_in_other_users_country_400(user_client):
    response = post(user_client, {"country": 1, "label": "PNL"})

    assert response.status_code == 400
    assert response.json() == {"country": ['Invalid pk "1" - object does not exist.']}
    assert not Party.objects.filter(label="PNL").exists()


@pytest.mark.parametrize(
    "user_client, positions, status",
    [
        (["add_party"], [], 201),
        (["add_party"], [position_body()], 403),
        (["add_partyposition"], [], 403),
        (["add_partyposition"], [position_body()], 403),
        (["add_party", "add_partyposition"], [position_body()], 201),
    ],
    indirect=["user_client"],
)
def test_create_with_positions_requires_both_add_permissions(
    user_client, test_user_country, positions, status
):
    response = post(
        user_client,
        {"country": test_user_country.id, "label": "PNL", "positions": positions},
    )

    assert response.status_code == status
    created = Party.objects.filter(label="PNL").exists()
    assert created == (status == 201)


@pytest.mark.parametrize("user_client", [["add_party"]], indirect=True)
def test_create_with_positions_without_add_partyposition_forbidden(
    user_client, test_user_country
):
    response = post(
        user_client,
        {
            "country": test_user_country.id,
            "label": "PNL",
            "positions": [position_body()],
        },
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Creating positions also requires the permission to add party "
        "positions."
    }


@pytest.mark.parametrize(
    "user_client", [["add_party", "add_partyposition"]], indirect=True
)
def test_create_with_position_in_other_users_chamber_400(
    user_client, test_user_country, parliament
):
    response = post(
        user_client,
        {
            "country": test_user_country.id,
            "label": "PNL",
            "positions": [position_body(chamber=parliament.id)],
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "positions": [
            {"chamber": [f'Invalid pk "{parliament.id}" - object does not exist.']}
        ]
    }
    assert not Party.objects.filter(label="PNL").exists()


@pytest.mark.parametrize("user_client", [["add_party"]], indirect=True)
def test_delete_with_only_add_permission_forbidden(user_client, user_party):
    response = user_client.delete(detail_url(user_party.id))

    assert response.status_code == 403
    assert Party.objects.filter(pk=user_party.pk).exists()


@pytest.mark.parametrize("user_client", [["change_party"]], indirect=True)
def test_update_with_change_permission_success(user_client, user_party):
    response = put(
        user_client, user_party.id, {"country": user_party.country_id, "label": "PNL"}
    )

    assert response.status_code == 200
    assert response.json()["label"] == "PNL"


@pytest.mark.parametrize("user_client", [["delete_party"]], indirect=True)
def test_delete_with_delete_permission_success(user_client, user_party):
    response = user_client.delete(detail_url(user_party.id))

    assert response.status_code == 204
    assert not Party.objects.filter(pk=user_party.pk).exists()


@pytest.mark.parametrize(
    "user_client", [["add_party", "change_party", "delete_party"]], indirect=True
)
@pytest.mark.parametrize("method", ["get", "head", "delete"])
def test_other_users_party_404(user_client, majority_party, method):
    response = getattr(user_client, method)(detail_url(majority_party.id))

    assert response.status_code == 404
    assert Party.objects.filter(pk=majority_party.pk).exists()


@pytest.mark.parametrize("user_client", [["change_party"]], indirect=True)
def test_update_other_users_party_404(user_client, majority_party, test_user_country):
    # whatever the body names as country, the party itself is out of reach
    for country in (1, test_user_country.id):
        response = put(
            user_client, majority_party.id, {"country": country, "label": "PSD"}
        )

        assert response.status_code == 404
    majority_party.refresh_from_db()
    assert majority_party.label == "majority"


def test_superuser_lists_parties_of_all_users(admin_client, user_party):
    response = admin_client.get(list_url())

    assert response.status_code == 200
    assert [p["id"] for p in response.json()] == [1, 2, user_party.id]


@pytest.mark.parametrize("method", ["get", "head"])
def test_superuser_gets_other_users_party(admin_client, user_party, method):
    response = getattr(admin_client, method)(detail_url(user_party.id))

    assert response.status_code == 200


def test_superuser_creates_in_other_users_country(admin_client, test_user_country):
    response = post(admin_client, {"country": test_user_country.id, "label": "PNL"})

    assert response.status_code == 201
    assert test_user_country.parties.get().label == "PNL"


def test_superuser_updates_other_users_party(admin_client, user_party):
    response = put(
        admin_client, user_party.id, {"country": user_party.country_id, "label": "PNL"}
    )

    assert response.status_code == 200
    user_party.refresh_from_db()
    assert user_party.label == "PNL"


def test_superuser_deletes_other_users_party(admin_client, user_party):
    response = admin_client.delete(detail_url(user_party.id))

    assert response.status_code == 204
    assert not Party.objects.filter(pk=user_party.pk).exists()
