from datetime import date, datetime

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


def write_country(
    api: Api,
    settings_id: int,
    timeline_id: int,
    country: contracts.Country,
    records: dict[type[BaseModel], list[BaseModel]],
) -> None:
    saved_country = _find_or_create_country(api, settings_id, country.name)
    for institution in records[contracts.Institution]:
        if institution.country_id == country.country_id:
            _write_institution(api, saved_country, timeline_id, institution, records)
    parties = [
        party
        for party in records[contracts.PoliticalParty]
        if party.country_id == country.country_id
    ]
    saved_parties = _find_or_create_parties(
        api, saved_country, [party.name for party in parties]
    )
    positions = [
        (saved_parties[party.name], position)
        for party in parties
        for position in records[contracts.PartyPosition]
        if position.political_party_id == party.political_party_id
    ]
    _find_or_create_positions(api, saved_country, timeline_id, positions)


def _write_institution(
    api: Api,
    country: dict,
    timeline_id: int,
    institution: contracts.Institution,
    records: dict[type[BaseModel], list[BaseModel]],
) -> None:
    branch, contract = BRANCHES[institution.branch]
    instances = [
        r for r in records[contract] if r.institution_id == institution.institution_id
    ]
    if not instances:
        return
    kind = _find_or_create_kind(
        api, country, institution.name, branch, _latest(instances).size
    )
    for instance in instances:
        if isinstance(instance, contracts.Cabinet):
            label = instance.name
        else:
            label = f"{institution.name} ({instance.valid_from})"
        _find_or_create_institution(api, country, timeline_id, kind, label, instance)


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
) -> None:
    for found in api.list("institution", kind=kind["id"]):
        if found["label"] == label:
            return
    api.create(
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
    api: Api, country: dict, labels: list[str]
) -> dict[str, dict]:
    """The saved party of each label, the missing ones created."""
    saved = {
        party["label"]: party for party in api.list("party", country=country["id"])
    }
    for label in labels:
        if label not in saved:
            saved[label] = api.create(
                "party",
                {"country": country["id"], "label": label},
                f"party '{label}' of {country['name']}",
            )
    return saved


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
