from datetime import UTC, datetime

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework.exceptions import NotAuthenticated, PermissionDenied

from common.models import (
    Institution,
    OfficeHolding,
    OfficeSpan,
    Party,
    PartyLeadership,
    PartyLeadershipStint,
    PartyMembership,
    PartyMembershipPeriod,
    Person,
    VirtualTimeline,
)

pytestmark = pytest.mark.django_db


def list_url() -> str:
    return reverse("person-list")


def detail_url(pk: int | str) -> str:
    return reverse("person-detail", args=[pk])


def post(client, data):
    return client.post(list_url(), data, content_type="application/json")


def put(client, pk: int | str, data):
    return client.put(detail_url(pk), data, content_type="application/json")


def at(year: int) -> datetime:
    """The start of `year`, as stored in a time frame."""
    return datetime(year, 1, 1, tzinfo=UTC)


def dt(year: int) -> str:
    """The start of `year`, as sent to the API."""
    return at(year).isoformat().replace("+00:00", "Z")


def person_body(country: int = 1, **fields) -> dict:
    """The request body of a person, overridden by fields."""
    return {
        "name": "John Smith",
        "citizenship": country,
        "dob": "1980-06-15",
        "dod": None,
        **fields,
    }


def person_json(person: Person) -> dict:
    """A person as returned by the list API."""
    return {
        "id": person.id,
        "sourceId": person.source_id,
        "name": person.name,
        "citizenship": person.country_id,
        "dob": person.dob.isoformat() if person.dob else None,
        "dod": person.dod.isoformat() if person.dod else None,
    }


def leadership_body(party, timeline, **fields) -> dict:
    """A nested leadership stint."""
    return {
        "partyId": party.id,
        "timelineIds": [timeline.id],
        "validFrom": dt(2020),
        "validTo": None,
        **fields,
    }


def membership_body(party, timeline, **fields) -> dict:
    return {
        "partyId": party.id,
        "timelineIds": [timeline.id],
        "validFrom": dt(2020),
        "validTo": None,
        **fields,
    }


def test_create_with_membership_success(
    admin_client,
    majority_party,
    default_timeline,
):
    response = post(
        admin_client,
        person_body(
            memberOf=[
                membership_body(
                    majority_party,
                    default_timeline,
                )
            ],
        ),
    )

    assert response.status_code == 201, response.json()

    person = Person.objects.get(pk=response.json()["id"])
    period = person.membership_periods.get()

    assert period.party_id == majority_party.id
    assert period.valid_from == at(2020)
    assert period.valid_to is None
    assert list(period.timelines.all()) == [default_timeline]

    assert len(response.json()["memberOf"]) == 1
    assert response.json()["leaderOf"] == []
    assert response.json()["offices"] == []


def office_body(institution, timeline, **fields) -> dict:
    """A nested office span."""
    return {
        "institutionId": institution.id,
        "role": "Minister",
        "isHead": False,
        "timelineIds": [timeline.id],
        "validFrom": dt(2022),
        "validTo": None,
        **fields,
    }


@pytest.fixture
def person() -> Person:
    return Person.objects.create(
        name="John Smith",
        country_id=1,
    )


@pytest.fixture
def user_person(test_user_country) -> Person:
    return Person.objects.create(
        name="Userland person",
        country=test_user_country,
    )


@pytest.fixture
def imported_person() -> Person:
    return Person.objects.create(
        name="Imported person",
        country_id=1,
        source_id="wp4-person-001",
    )


@pytest.fixture
def majority_party() -> Party:
    return Party.objects.get(pk=1)


@pytest.fixture
def government() -> Institution:
    return Institution.objects.get(pk=1)


@pytest.fixture
def default_timeline(test_settings) -> VirtualTimeline:
    return test_settings.timelines.get(label=VirtualTimeline.DEFAULT_LABEL)


# AC1: list, retrieve and head


def test_list_success(admin_client, person):
    response = admin_client.get(list_url())

    assert response.status_code == 200
    assert person_json(person) in response.json()


def test_list_without_satellites(admin_client, person):
    response = admin_client.get(list_url())

    assert response.status_code == 200

    result = next(p for p in response.json() if p["id"] == person.id)

    assert "memberOf" not in result
    assert "leaderOf" not in result
    assert "offices" not in result


def test_get_by_id_success(admin_client, person):
    response = admin_client.get(detail_url(person.id))

    assert response.status_code == 200
    assert response.json() == {
        **person_json(person),
        "leaderOf": [],
        "offices": [],
        "memberOf": [],
    }


def test_head_success_without_body(admin_client, person):
    response = admin_client.head(detail_url(person.id))

    assert response.status_code == 200
    assert response.content == b""


def test_list_filtered_by_country(admin_client, person, user_person):
    response = admin_client.get(
        list_url(),
        {"country": user_person.country_id},
    )

    assert response.status_code == 200
    assert response.json() == [person_json(user_person)]


def test_list_filtered_by_unknown_country_empty(admin_client):
    response = admin_client.get(list_url(), {"country": 0})

    assert response.status_code == 200
    assert response.json() == []


def test_list_invalid_filter_400(admin_client):
    response = admin_client.get(list_url(), {"country": "Testland"})

    assert response.status_code == 400
    assert response.json() == {"country": ["A valid integer is required."]}


@pytest.mark.parametrize("method", ["get", "head", "put", "delete"])
def test_missing_person_404(admin_client, method):
    response = getattr(admin_client, method)(detail_url(0))

    assert response.status_code == 404


# AC1 and AC2: create, update and delete


def test_create_success(admin_client):
    response = post(admin_client, person_body())

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])

    assert person.name == "John Smith"
    assert person.country_id == 1

    assert response.json() == {
        **person_json(person),
        "leaderOf": [],
        "offices": [],
        "memberOf": [],
    }


def test_create_without_data_400(admin_client):
    response = post(admin_client, {})

    assert response.status_code == 400
    assert response.json() == {
        "name": ["This field is required."],
        "citizenship": ["This field is required."],
    }


@pytest.mark.parametrize("dod", ["1970-01-01", "1980-06-15"])
def test_create_with_invalid_death_date_400(admin_client, dod):
    response = post(
        admin_client,
        person_body(dod=dod),
    )

    assert response.status_code == 400
    assert response.json() == {"dod": ["Date of death must follow date of birth."]}

    assert not Person.objects.filter(name="John Smith").exists()


def test_update_success(admin_client, person):
    response = put(
        admin_client,
        person.id,
        person_body(name="Updated person"),
    )

    assert response.status_code == 200

    person.refresh_from_db()

    assert person.name == "Updated person"
    assert response.json() == person_json(person)


@pytest.mark.parametrize("field", ["memberOf", "leaderOf", "offices"])
def test_update_with_satellites_400(admin_client, person, field):
    response = put(
        admin_client,
        person.id,
        person_body(
            name="Updated person",
            **{field: []},
        ),
    )

    assert response.status_code == 400
    assert field in response.json()

    person.refresh_from_db()
    assert person.name == "John Smith"


def test_patch_not_allowed(admin_client, person):
    response = admin_client.patch(
        detail_url(person.id),
        {"name": "Updated person"},
        content_type="application/json",
    )

    assert response.status_code == 405


def test_delete_success(admin_client, person):
    response = admin_client.delete(detail_url(person.id))

    assert response.status_code == 204
    assert response.content == b""

    assert not Person.objects.filter(pk=person.pk).exists()


# AC2: nested satellite creation


def test_create_with_leadership_success(admin_client, majority_party, default_timeline):
    response = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
        ),
    )

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])
    stint = person.leadership_stints.get()

    assert stint.party_id == majority_party.id
    assert stint.valid_from == at(2020)
    assert stint.valid_to is None
    assert list(stint.timelines.all()) == [default_timeline]

    assert len(response.json()["leaderOf"]) == 1
    assert response.json()["offices"] == []


def test_create_with_office_success(admin_client, government, default_timeline):
    response = post(
        admin_client,
        person_body(offices=[office_body(government, default_timeline)]),
    )

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])
    office = person.office_spans.get()

    assert office.institution_id == government.id
    assert office.role == "Minister"
    assert office.is_head is False
    assert office.valid_from == at(2022)
    assert list(office.timelines.all()) == [default_timeline]

    assert len(response.json()["offices"]) == 1
    assert response.json()["leaderOf"] == []


def test_create_with_all_satellites_success(
    admin_client,
    majority_party,
    government,
    default_timeline,
):
    response = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
            offices=[office_body(government, default_timeline)],
        ),
    )

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])

    assert person.membership_periods.count() == 1
    assert person.leadership_stints.count() == 1
    assert person.office_spans.count() == 1

    assert len(response.json()["memberOf"]) == 1
    assert len(response.json()["leaderOf"]) == 1
    assert len(response.json()["offices"]) == 1

    detail = admin_client.get(detail_url(person.id))

    assert detail.status_code == 200
    assert detail.json() == response.json()


def test_list_excludes_existing_satellites(
    admin_client,
    majority_party,
    government,
    default_timeline,
):
    created = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
            offices=[office_body(government, default_timeline)],
        ),
    )

    assert created.status_code == 201

    person = Person.objects.get(pk=created.json()["id"])

    response = admin_client.get(list_url())

    assert response.status_code == 200

    result = next(p for p in response.json() if p["id"] == person.id)

    assert result == person_json(person)


def test_create_with_empty_satellites_success(admin_client):
    response = post(
        admin_client,
        person_body(leaderOf=[], offices=[]),
    )

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])

    assert not person.leadership_stints.exists()
    assert not person.office_spans.exists()

    assert response.json()["leaderOf"] == []
    assert response.json()["offices"] == []


# AC2: nested validation and atomicity


@pytest.mark.parametrize("field", ["leaderOf", "offices"])
def test_create_without_nested_timeline_400(
    admin_client,
    majority_party,
    government,
    default_timeline,
    field,
):
    item = (
        leadership_body(majority_party, default_timeline)
        if field == "leaderOf"
        else office_body(government, default_timeline)
    )

    item.pop("timelineIds")

    response = post(
        admin_client,
        person_body(**{field: [item]}),
    )

    assert response.status_code == 400

    assert not Person.objects.filter(name="John Smith").exists()


def test_create_with_invalid_office_400_creates_nothing(
    admin_client,
    majority_party,
    government,
    default_timeline,
):
    response = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
            offices=[
                office_body(
                    government,
                    default_timeline,
                    validTo=dt(2021),
                )
            ],
        ),
    )

    assert response.status_code == 400

    assert not Person.objects.filter(name="John Smith").exists()

    assert not PartyLeadership.objects.filter(person__name="John Smith").exists()

    assert not OfficeHolding.objects.filter(person__name="John Smith").exists()


def test_nested_errors_are_reported_in_input_order(
    admin_client,
    majority_party,
    default_timeline,
):
    response = post(
        admin_client,
        person_body(
            leaderOf=[
                leadership_body(majority_party, default_timeline),
                leadership_body(
                    majority_party,
                    default_timeline,
                    partyId=0,
                ),
                leadership_body(majority_party, default_timeline),
            ]
        ),
    )

    assert response.status_code == 400

    assert response.json() == {
        "leader_of": [
            {},
            {"party_id": ['Invalid pk "0" - object does not exist.']},
            {},
        ]
    }

    assert not Person.objects.filter(name="John Smith").exists()


def test_create_rolls_back_after_persistence_error(
    admin_client,
    majority_party,
    government,
    default_timeline,
    monkeypatch,
):
    from api.serializers._office_holding import (
        OfficeHoldingCreateSerializer,
    )

    office_creation_attempted = False

    def fail_create(self, validated_data):
        nonlocal office_creation_attempted
        office_creation_attempted = True
        person = validated_data["person"]

        # Confirm that persistence has already started.
        assert Person.objects.filter(pk=person.pk).exists()
        assert person.leadership_stints.exists()
        assert person.membership_periods.exists()

        raise ValidationError("Office creation failed.")

    monkeypatch.setattr(
        OfficeHoldingCreateSerializer,
        "create",
        fail_create,
    )

    counts_before = (
        Person.objects.count(),
        PartyLeadership.objects.count(),
        PartyLeadershipStint.objects.count(),
        PartyMembership.objects.count(),
        PartyMembershipPeriod.objects.count(),
        OfficeHolding.objects.count(),
        OfficeSpan.objects.count(),
    )

    response = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
            offices=[office_body(government, default_timeline)],
        ),
    )

    assert response.status_code == 400
    assert office_creation_attempted

    assert (
        Person.objects.count(),
        PartyLeadership.objects.count(),
        PartyLeadershipStint.objects.count(),
        PartyMembership.objects.count(),
        PartyMembershipPeriod.objects.count(),
        OfficeHolding.objects.count(),
        OfficeSpan.objects.count(),
    ) == counts_before

    assert not Person.objects.filter(name="John Smith").exists()


# AC2: chronological ordering


def test_detail_shows_leadership_in_chronological_order(
    admin_client,
    majority_party,
    default_timeline,
):
    response = post(
        admin_client,
        person_body(
            memberOf=[
                membership_body(majority_party, default_timeline, validFrom=dt(2010)),
            ],
            leaderOf=[
                leadership_body(
                    majority_party,
                    default_timeline,
                    validFrom=dt(2024),
                    validTo=dt(2025),
                ),
                leadership_body(
                    majority_party,
                    default_timeline,
                    validFrom=dt(2010),
                    validTo=dt(2015),
                ),
            ],
        ),
    )

    assert response.status_code == 201

    detail = admin_client.get(detail_url(response.json()["id"]))

    assert detail.status_code == 200

    assert [stint["validFrom"] for stint in detail.json()["leaderOf"]] == [
        dt(2010),
        dt(2024),
    ]


def test_detail_shows_offices_in_chronological_order(
    admin_client,
    government,
    default_timeline,
):
    response = post(
        admin_client,
        person_body(
            offices=[
                office_body(
                    government,
                    default_timeline,
                    role="Later office",
                    validFrom=dt(2024),
                    validTo=dt(2025),
                ),
                office_body(
                    government,
                    default_timeline,
                    role="Earlier office",
                    validFrom=dt(2010),
                    validTo=dt(2015),
                ),
            ]
        ),
    )

    assert response.status_code == 201

    detail = admin_client.get(detail_url(response.json()["id"]))

    assert detail.status_code == 200

    assert [office["role"] for office in detail.json()["offices"]] == [
        "Earlier office",
        "Later office",
    ]


# AC2: update preserves existing satellites


def test_update_preserves_satellites(
    admin_client,
    majority_party,
    government,
    default_timeline,
):
    created = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
            offices=[office_body(government, default_timeline)],
        ),
    )

    assert created.status_code == 201

    person = Person.objects.get(pk=created.json()["id"])

    membership_ids = list(person.membership_periods.values_list("id", flat=True))
    leadership_ids = list(person.leadership_stints.values_list("id", flat=True))
    office_ids = list(person.office_spans.values_list("id", flat=True))

    response = put(
        admin_client,
        person.id,
        person_body(name="Updated person"),
    )

    assert response.status_code == 200

    person.refresh_from_db()

    assert person.name == "Updated person"

    assert list(person.leadership_stints.values_list("id", flat=True)) == leadership_ids

    assert list(person.office_spans.values_list("id", flat=True)) == office_ids
    assert (
        list(person.membership_periods.values_list("id", flat=True)) == membership_ids
    )


# AC2: cascading deletion


def test_delete_cascades_to_satellites(
    admin_client,
    majority_party,
    government,
    default_timeline,
):
    created = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[leadership_body(majority_party, default_timeline)],
            offices=[office_body(government, default_timeline)],
        ),
    )

    assert created.status_code == 201

    person = Person.objects.get(pk=created.json()["id"])

    period = person.membership_periods.get()
    stint = person.leadership_stints.get()
    office = person.office_spans.get()

    membership_id = period.subject_id
    leadership_id = stint.subject_id
    holding_id = office.subject_id

    response = admin_client.delete(detail_url(person.id))

    assert response.status_code == 204
    assert response.content == b""

    assert not Person.objects.filter(pk=person.pk).exists()

    assert not PartyMembership.objects.filter(pk=membership_id).exists()
    assert not PartyMembershipPeriod.objects.filter(pk=period.pk).exists()

    assert not PartyLeadership.objects.filter(pk=leadership_id).exists()

    assert not PartyLeadershipStint.objects.filter(pk=stint.pk).exists()

    assert not OfficeHolding.objects.filter(pk=holding_id).exists()

    assert not OfficeSpan.objects.filter(pk=office.pk).exists()

    # Related parties and institutions must be preserved.
    assert Party.objects.filter(pk=majority_party.pk).exists()

    assert Institution.objects.filter(pk=government.pk).exists()


# AC3: authentication and authorization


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
def test_anonymous_forbidden(client, person, method, on_detail):
    url = detail_url(person.id) if on_detail else list_url()

    response = getattr(client, method)(url)

    assert response.status_code == 403
    assert Person.objects.filter(pk=person.pk).exists()


def test_list_anonymous_forbidden_message(client):
    response = client.get(list_url())

    assert response.status_code == 403
    assert response.json() == {"detail": str(NotAuthenticated.default_detail)}


def test_list_without_permissions_shows_own_people(user_client, person, user_person):
    response = user_client.get(list_url())

    assert response.status_code == 200
    assert response.json() == [person_json(user_person)]


def test_list_filtered_by_other_users_country_empty(user_client, person, user_person):
    response = user_client.get(
        list_url(),
        {"country": person.country_id},
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("method", ["get", "head"])
def test_get_own_person_without_permissions_success(user_client, user_person, method):
    response = getattr(user_client, method)(detail_url(user_person.id))

    assert response.status_code == 200


def test_create_without_permissions_forbidden(user_client, test_user_country):
    response = post(
        user_client,
        person_body(test_user_country.id),
    )

    assert response.status_code == 403
    assert response.json() == {"detail": str(PermissionDenied.default_detail)}

    assert not Person.objects.filter(name="John Smith").exists()


def test_update_without_permissions_forbidden(user_client, user_person):
    response = put(
        user_client,
        user_person.id,
        person_body(
            user_person.country_id,
            name="Updated person",
        ),
    )

    assert response.status_code == 403

    user_person.refresh_from_db()
    assert user_person.name == "Userland person"


def test_delete_without_permissions_forbidden(user_client, user_person):
    response = user_client.delete(detail_url(user_person.id))

    assert response.status_code == 403
    assert Person.objects.filter(pk=user_person.pk).exists()


@pytest.mark.parametrize("user_client", [["add_person"]], indirect=True)
def test_create_with_add_permission_success(user_client, test_user_country):
    response = post(
        user_client,
        person_body(test_user_country.id),
    )

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])
    assert person.country_id == test_user_country.id


@pytest.mark.parametrize("user_client", [["add_person"]], indirect=True)
def test_create_in_other_users_country_400(user_client):
    response = post(user_client, person_body(country=1))

    assert response.status_code == 400

    assert not Person.objects.filter(name="John Smith").exists()


@pytest.mark.parametrize("user_client", [["change_person"]], indirect=True)
def test_update_with_change_permission_success(user_client, user_person):
    response = put(
        user_client,
        user_person.id,
        person_body(
            user_person.country_id,
            name="Updated person",
        ),
    )

    assert response.status_code == 200

    user_person.refresh_from_db()
    assert user_person.name == "Updated person"


@pytest.mark.parametrize("user_client", [["change_person"]], indirect=True)
def test_update_to_other_users_country_400(user_client, user_person):
    original_country = user_person.country_id

    response = put(
        user_client,
        user_person.id,
        person_body(country=1, name="Updated person"),
    )

    assert response.status_code == 400

    user_person.refresh_from_db()

    assert user_person.country_id == original_country
    assert user_person.name == "Userland person"


@pytest.mark.parametrize("user_client", [["delete_person"]], indirect=True)
def test_delete_with_delete_permission_success(user_client, user_person):
    response = user_client.delete(detail_url(user_person.id))

    assert response.status_code == 204

    assert not Person.objects.filter(pk=user_person.pk).exists()


@pytest.mark.parametrize("user_client", [["add_person"]], indirect=True)
def test_delete_with_only_add_permission_forbidden(user_client, user_person):
    response = user_client.delete(detail_url(user_person.id))

    assert response.status_code == 403

    assert Person.objects.filter(pk=user_person.pk).exists()


@pytest.mark.parametrize(
    "user_client",
    [["add_person", "change_person", "delete_person"]],
    indirect=True,
)
@pytest.mark.parametrize("method", ["get", "head", "put", "delete"])
def test_other_users_person_forbidden(user_client, person, method):
    response = getattr(user_client, method)(detail_url(person.id))

    assert response.status_code == 403
    assert Person.objects.filter(pk=person.pk).exists()


def test_superuser_lists_people_of_all_users(admin_client, person, user_person):
    response = admin_client.get(list_url())

    assert response.status_code == 200

    ids = {p["id"] for p in response.json()}

    assert person.id in ids
    assert user_person.id in ids


@pytest.mark.parametrize("method", ["get", "head"])
def test_superuser_gets_other_users_person(admin_client, user_person, method):
    response = getattr(admin_client, method)(detail_url(user_person.id))

    assert response.status_code == 200


def test_superuser_creates_in_other_users_country(admin_client, test_user_country):
    response = post(
        admin_client,
        person_body(test_user_country.id),
    )

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])

    assert person.country_id == test_user_country.id


def test_superuser_updates_other_users_person(admin_client, user_person):
    response = put(
        admin_client,
        user_person.id,
        person_body(
            user_person.country_id,
            name="Updated person",
        ),
    )

    assert response.status_code == 200

    user_person.refresh_from_db()
    assert user_person.name == "Updated person"


def test_superuser_deletes_other_users_person(admin_client, user_person):
    response = admin_client.delete(detail_url(user_person.id))

    assert response.status_code == 204

    assert not Person.objects.filter(pk=user_person.pk).exists()


def test_create_with_overlapping_leadership_stints_400(
    admin_client,
    majority_party,
    default_timeline,
):
    counts_before = (
        Person.objects.count(),
        PartyLeadership.objects.count(),
        PartyLeadershipStint.objects.count(),
    )

    response = post(
        admin_client,
        person_body(
            memberOf=[membership_body(majority_party, default_timeline)],
            leaderOf=[
                leadership_body(
                    majority_party,
                    default_timeline,
                    validFrom=dt(2020),
                    validTo=dt(2025),
                ),
                leadership_body(
                    majority_party,
                    default_timeline,
                    validFrom=dt(2022),
                    validTo=dt(2024),
                ),
            ],
        ),
    )

    assert response.status_code == 400

    errors = response.json()["leader_of"]

    assert len(errors) == 2
    assert errors[0] == {}
    assert errors[1]["non_field_errors"]

    assert (
        Person.objects.count(),
        PartyLeadership.objects.count(),
        PartyLeadershipStint.objects.count(),
    ) == counts_before


@pytest.mark.parametrize(
    "user_client",
    ["add_person"],
    indirect=True,
)
def test_create_with_leadership_without_permission_403(user_client):
    response = post(
        user_client,
        person_body(leaderOf=[{}]),
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "user_client",
    ["add_person"],
    indirect=True,
)
def test_create_with_offices_without_permission_403(user_client):
    response = post(
        user_client,
        person_body(offices=[{}]),
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "user_client",
    [["add_person"]],
    indirect=True,
)
def test_create_with_snake_case_leadership_without_permission_403(
    user_client,
):
    response = post(
        user_client,
        person_body(leader_of=[{}]),
    )

    assert response.status_code == 403


def test_create_with_leadership_without_membership_400(
    admin_client, majority_party, default_timeline
):
    response = post(
        admin_client,
        person_body(leaderOf=[leadership_body(majority_party, default_timeline)]),
    )

    assert response.status_code == 400
    assert response.json()["leader_of"] == [
        {
            "non_field_errors": [
                "The person must be a valid member of the party "
                "on all applicable timelines throughout the "
                "entire leadership stint."
            ]
        }
    ]
    assert not Person.objects.filter(name="John Smith").exists()


# Source ID


def test_get_by_source_id_success(admin_client, imported_person):
    response = admin_client.get(detail_url("wp4-person-001"))

    assert response.status_code == 200
    assert response.json() == {
        **person_json(imported_person),
        "leaderOf": [],
        "offices": [],
        "memberOf": [],
    }


def test_get_by_numeric_source_id_when_no_person_has_that_id(admin_client):
    person = Person.objects.create(name="Imported", country_id=1, source_id="9999")

    response = admin_client.get(detail_url("9999"))

    assert response.status_code == 200
    assert response.json()["id"] == person.id


def test_get_by_id_before_an_equal_source_id(admin_client, person):
    Person.objects.create(name="Imported", country_id=1, source_id=str(person.id))

    response = admin_client.get(detail_url(person.id))

    assert response.status_code == 200
    assert response.json()["id"] == person.id


def test_unknown_source_id_404(admin_client):
    response = admin_client.get(detail_url("wp4-unknown"))

    assert response.status_code == 404


def test_other_users_person_by_source_id_forbidden(user_client, imported_person):
    response = user_client.get(detail_url("wp4-person-001"))

    assert response.status_code == 403


def test_update_by_source_id_success(admin_client, imported_person):
    response = put(admin_client, "wp4-person-001", person_body(name="Updated person"))

    assert response.status_code == 200

    imported_person.refresh_from_db()

    assert imported_person.name == "Updated person"
    assert response.json() == person_json(imported_person)


def test_delete_by_source_id_success(admin_client, imported_person):
    response = admin_client.delete(detail_url("wp4-person-001"))

    assert response.status_code == 204
    assert not Person.objects.filter(pk=imported_person.pk).exists()


def test_create_with_source_id_success(admin_client):
    response = post(admin_client, person_body(sourceId="wp4-person-002"))

    assert response.status_code == 201

    person = Person.objects.get(pk=response.json()["id"])

    assert person.source_id == "wp4-person-002"


def test_create_with_taken_source_id_400(admin_client, imported_person):
    response = post(admin_client, person_body(sourceId="wp4-person-001"))

    assert response.status_code == 400
    assert response.json() == {
        "non_field_errors": [
            "The fields citizenship, source_id must make a unique set."
        ]
    }
    assert Person.objects.filter(source_id="wp4-person-001").count() == 1


def test_create_with_empty_source_id_400(admin_client):
    response = post(admin_client, person_body(sourceId=""))

    assert response.status_code == 400
    assert response.json() == {"source_id": ["This field may not be blank."]}
    assert not Person.objects.filter(name="John Smith").exists()
