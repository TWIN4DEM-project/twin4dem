from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from twin4dem_data_contracts import models as contracts

from common.models import InstitutionBranch

from ._api import Api
from ._exceptions import DataImportError

type Instance = contracts.Cabinet | contracts.Chamber | contracts.Court

BRANCHES: dict[str, tuple[InstitutionBranch, type[Instance]]] = {
    "executive": (InstitutionBranch.EXECUTIVE, contracts.Cabinet),
    "legislative": (InstitutionBranch.LEGISLATIVE, contracts.Chamber),
    "judicial": (InstitutionBranch.JUDICIARY, contracts.Court),
}


def find_settings(api: Api, label: str) -> int:
    """The id of the logged-in user's settings with `label`."""
    for settings in api.list("settings"):
        if settings["label"] == label:
            return settings["id"]
    raise DataImportError(f"settings '{label}' not found.")


def find_timeline(api: Api, settings_id: int, label: str) -> int:
    """The id of the timeline with `label` in the settings `settings_id`."""
    for timeline in api.list("timeline"):
        if timeline["userSettings"] == settings_id and timeline["label"] == label:
            return timeline["id"]
    raise DataImportError(f"timeline '{label}' not found.")


def check_person_references(records: dict[type[BaseModel], list[BaseModel]]) -> None:
    """
    Raises a DataImportError at the first person whose country is not in
    country.csv, or at the first party membership, leadership stint or office
    whose person is not in person.csv. Persons are written country by country,
    so such rows would otherwise be skipped without a word.
    """
    countries = {country.country_id for country in records[contracts.Country]}
    for line, person in enumerate(records[contracts.Person], start=2):
        if person.country_id not in countries:
            raise DataImportError(
                f"person.csv line {line}: country_id: {person.country_id} "
                "is not in country.csv."
            )
    persons = {person.person_id for person in records[contracts.Person]}
    for file_name, contract in (
        ("party-membership.csv", contracts.PartyMembership),
        ("party-leadership.csv", contracts.PartyLeadership),
        ("office-holding.csv", contracts.OfficeHolding),
    ):
        for line, row in enumerate(records[contract], start=2):
            if row.person_id not in persons:
                raise DataImportError(
                    f"{file_name} line {line}: person_id: {row.person_id} "
                    "is not in person.csv."
                )


def write_country(
    api: Api,
    settings_id: int,
    timeline_id: int,
    country: contracts.Country,
    records: dict[type[BaseModel], list[BaseModel]],
) -> None:
    saved_country = _find_or_create_country(api, settings_id, country.name)
    saved_institutions: dict[UUID, dict] = {}
    for institution in records[contracts.Institution]:
        if institution.country_id == country.country_id:
            saved_institutions |= _write_institution(
                api, saved_country, timeline_id, institution, records
            )
    parties = [
        party
        for party in records[contracts.PoliticalParty]
        if party.country_id == country.country_id
    ]
    saved_parties = _find_or_create_parties(api, saved_country, parties)
    positions = [
        (saved_parties[position.political_party_id], position)
        for position in records[contracts.PartyPosition]
        if position.political_party_id in saved_parties
    ]
    _find_or_create_positions(api, saved_country, timeline_id, positions)
    persons = [
        person
        for person in records[contracts.Person]
        if person.country_id == country.country_id
    ]
    _find_or_create_persons(
        api,
        saved_country,
        timeline_id,
        persons,
        records,
        saved_parties,
        saved_institutions,
    )


def _write_institution(
    api: Api,
    country: dict,
    timeline_id: int,
    institution: contracts.Institution,
    records: dict[type[BaseModel], list[BaseModel]],
) -> dict[UUID, dict]:
    """
    The saved institution of each cabinet, chamber or court record of
    `institution`, by the id of the record.
    """
    branch, contract = BRANCHES[institution.branch]
    instances = [
        r for r in records[contract] if r.institution_id == institution.institution_id
    ]
    if not instances:
        return {}
    kind = _find_or_create_kind(
        api, country, institution.name, branch, _latest(instances).size
    )
    saved = {}
    for instance in instances:
        if isinstance(instance, contracts.Cabinet):
            label = instance.name
        else:
            label = f"{institution.name} ({instance.valid_from})"
        saved[_instance_id(instance)] = _find_or_create_institution(
            api, country, timeline_id, kind, label, instance
        )
    return saved


def _instance_id(instance: Instance) -> UUID:
    if isinstance(instance, contracts.Cabinet):
        return instance.cabinet_id
    if isinstance(instance, contracts.Chamber):
        return instance.chamber_id
    return instance.court_id


def _find_or_create_country(api: Api, settings_id: int, name: str) -> dict:
    for found in api.list("country"):
        if found["userSettings"] == settings_id and found["name"] == name:
            return found
    return api.create(
        "country", {"userSettings": settings_id, "name": name}, f"country '{name}'"
    )


def _find_or_create_kind(
    api: Api, country: dict, name: str, branch: InstitutionBranch, size: int
) -> dict:
    for found in api.list("institution-kind", country=country["id"], branch=branch):
        if found["name"] == name:
            return found
    return api.create(
        "institution-kind",
        {"country": country["id"], "name": name, "branch": branch, "size": size},
        f"{branch} institution '{name}' of {country['name']}",
    )


def _find_or_create_institution(
    api: Api,
    country: dict,
    timeline_id: int,
    kind: dict,
    label: str,
    instance: Instance,
) -> dict:
    for found in api.list("institution", kind=kind["id"]):
        if found["label"] == label:
            return found
    return api.create(
        "institution",
        {
            "country": country["id"],
            "kind": kind["id"],
            "label": label,
            "size": instance.size,
            "timeFrames": [
                {
                    "validFrom": instance.valid_from,
                    "validTo": instance.valid_to,
                    "timelines": [timeline_id],
                }
            ],
        },
        f"institution '{label}' of {country['name']}",
    )


def _latest(instances: list[Instance]) -> Instance:
    """
    The record that ends last. A record without an end date is still active,
    so it is the latest.
    """
    return max(instances, key=lambda r: r.valid_to or date.max)


def _find_or_create_parties(
    api: Api, country: dict, parties: list[contracts.PoliticalParty]
) -> dict[UUID, dict]:
    """
    The saved party of each record, by the id of the record. A party is found
    or created by its name, so records with the same name share one party.
    """
    saved = {
        party["label"]: party for party in api.list("party", country=country["id"])
    }
    for party in parties:
        if party.name not in saved:
            saved[party.name] = api.create(
                "party",
                {"country": country["id"], "label": party.name},
                f"party '{party.name}' of {country['name']}",
            )
    return {party.political_party_id: saved[party.name] for party in parties}


def _find_or_create_positions(
    api: Api,
    country: dict,
    timeline_id: int,
    positions: list[tuple[dict, contracts.PartyPosition]],
) -> None:
    """
    Each position of a saved party, without a chamber, unless the party already
    has a position starting on the same day. The missing ones are created in one
    request.
    """
    saved = {(p["party"], _start_day(p)) for p in api.list("party-position")}
    missing = [
        {
            "party": party["id"],
            "chamber": None,
            "timeline": timeline_id,
            "position": position.position,
            "validFrom": position.valid_from,
            "validTo": position.valid_to,
        }
        for party, position in positions
        if (party["id"], position.valid_from) not in saved
    ]
    if missing:
        api.create("party-position", missing, f"party positions of {country['name']}")


def _start_day(position: dict) -> date | None:
    start = position["validFrom"]
    return datetime.fromisoformat(start).date() if start else None


def _find_or_create_persons(
    api: Api,
    country: dict,
    timeline_id: int,
    persons: list[contracts.Person],
    records: dict[type[BaseModel], list[BaseModel]],
    saved_parties: dict[UUID, dict],
    saved_institutions: dict[UUID, dict],
) -> None:
    """
    Each person record with their party memberships, leadership stints and
    offices, unless a person of the country already has its linkage key as
    source id. That person is left as it is, without the memberships, stints
    and offices.
    """
    saved = {
        saved_person["sourceId"]
        for saved_person in api.list("person", country=country["id"])
    }
    for person in persons:
        if person.linkage_key not in saved:
            api.create(
                "person",
                {
                    "sourceId": person.linkage_key,
                    "name": person.name,
                    "citizenship": country["id"],
                    "dob": person.dob,
                    "dod": person.dod,
                    "memberOf": _party_time_frames(
                        person,
                        "party-membership.csv",
                        records[contracts.PartyMembership],
                        saved_parties,
                        country,
                        timeline_id,
                    ),
                    "leaderOf": _party_time_frames(
                        person,
                        "party-leadership.csv",
                        records[contracts.PartyLeadership],
                        saved_parties,
                        country,
                        timeline_id,
                    ),
                    "offices": _offices(
                        person,
                        records[contracts.OfficeHolding],
                        saved_institutions,
                        country,
                        timeline_id,
                    ),
                },
                f"person '{person.name}' ({person.linkage_key}) of {country['name']}",
            )


def _party_time_frames(
    person: contracts.Person,
    file_name: str,
    time_frames: list[contracts.PartyMembership | contracts.PartyLeadership],
    saved_parties: dict[UUID, dict],
    country: dict,
    timeline_id: int,
) -> list[dict]:
    return [
        {
            "partyId": _saved_id(
                saved_parties,
                frame.political_party_id,
                f"{file_name} line {line}: political_party_id",
                f"political party of {country['name']}",
            ),
            "timelineIds": [timeline_id],
            "validFrom": frame.valid_from,
            "validTo": frame.valid_to,
        }
        for line, frame in enumerate(time_frames, start=2)
        if frame.person_id == person.person_id
    ]


def _offices(
    person: contracts.Person,
    offices: list[contracts.OfficeHolding],
    saved_institutions: dict[UUID, dict],
    country: dict,
    timeline_id: int,
) -> list[dict]:
    return [
        {
            "institutionId": _saved_id(
                saved_institutions,
                office.institution_instance_id,
                f"office-holding.csv line {line}: institution_instance_id",
                f"{office.institution_type} of {country['name']}",
            ),
            "role": office.role,
            # an empty cell means the person is not the head
            "isHead": bool(office.is_head),
            "timelineIds": [timeline_id],
            "validFrom": office.valid_from,
            "validTo": office.valid_to,
        }
        for line, office in enumerate(offices, start=2)
        if office.person_id == person.person_id
    ]


def _saved_id(saved: dict[UUID, dict], record_id: UUID, where: str, what: str) -> int:
    """
    The id of the saved record of `record_id`. Raises a DataImportError that
    names the row, `where`, when `record_id` is not a `what`.
    """
    if record_id not in saved:
        raise DataImportError(f"{where}: {record_id} is not a {what}.")
    return saved[record_id]["id"]
