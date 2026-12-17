"""Build the compressed Django baseline fixture from WP4 French data."""

from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import date
import gzip
import json
import logging
from pathlib import Path
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.management.base import CommandError
from django.db import models

from common.models import (
    CabinetPayload,
    ChamberPayload,
    Country,
    CourtPayload,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    InstitutionTimeFrame,
    OfficeHolding,
    OfficeSpan,
    Party,
    PartyMembership,
    PartyMembershipPeriod,
    PartyPosition,
    PartyPositionTimeFrame,
    Person,
)

from ._classifier import classify_office_role
from ._conflicts import check_institution_conflicts
from ._reader import read_wp4_data, resolve_data_root

logger = logging.getLogger(__name__)

TARGET_COUNTRY = "France"

JUDICIARY_SIZES: dict[str, int] = {
    "France": 9,
    "Czech Republic": 15,
    "Hungary": 15,
    "Netherlands": 36,
}

FRANCE_JUDICIARY_INSTITUTION = "Constitutional Council of France"
FRANCE_JUDICIARY_START = date(1958, 10, 4)

PLACEHOLDER_SETTINGS_ID = 1
PLACEHOLDER_TIMELINE_ID = 1

DEFAULT_FIXTURE_PATH = (
    Path(settings.BASE_DIR) / "common" / "fixtures" / "baseline.json.gz"
)
DEFAULT_CONFLICTS_DIR = Path(settings.BASE_DIR).parent / "var" / "baseline-conflicts"

_BRANCH_MAP = {
    "executive": InstitutionBranch.EXECUTIVE,
    "legislative": InstitutionBranch.LEGISLATIVE,
    "judicial": InstitutionBranch.JUDICIARY,
}


def build_baseline_fixture(
    source: Path,
    output: Path = DEFAULT_FIXTURE_PATH,
    conflicts_dir: Path = DEFAULT_CONFLICTS_DIR,
) -> None:
    """Convert WP4 French data into a compressed Django fixture archive.

    :param source: Path to a WP4 directory or ``.zip`` archive.
    :param output: Target ``.json.gz`` fixture path.
    :param conflicts_dir: Output directory for office-holding conflict CSVs.
    :raises CommandError: If the source or target ``France`` record is missing.
    """
    with ExitStack() as stack:
        data_root = resolve_data_root(source, stack)
        wp4 = read_wp4_data(data_root)
    entries = _assemble_fixture(wp4, conflicts_dir)
    _write_fixture(output, entries)
    _log_summary(output, entries)


def _assemble_fixture(wp4: dict[str, Any], conflicts_dir: Path) -> list[dict[str, Any]]:
    france = _find_france(wp4["country"])
    pks: Counter[str] = Counter()
    entries: list[dict[str, Any]] = []

    country_pk = _add_country(entries, pks, france.name)
    inst_map = _add_institutions(entries, pks, country_pk, france.country_id, wp4)
    party_map = _add_parties(entries, pks, country_pk, france.country_id, wp4)
    person_map = _add_persons(entries, pks, country_pk, france.country_id, wp4)
    _add_memberships(entries, pks, person_map, party_map, wp4["party_membership"])
    _add_offices(
        entries, pks, person_map, inst_map, wp4["office_holding"], conflicts_dir
    )
    return entries


def _find_france(countries: list[Any]) -> Any:
    for country in countries:
        if country.name == TARGET_COUNTRY:
            return country
    raise CommandError(f"Country '{TARGET_COUNTRY}' not found in WP4 country data.")


def _next_pk(pks: Counter[str], model: type[models.Model]) -> int:
    label = model._meta.label_lower
    pks[label] += 1
    return pks[label]


def _iso_dt(value: date | None) -> str | None:
    return f"{value.isoformat()}T00:00:00Z" if value is not None else None


def _iso_date(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _append(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    model: type[models.Model],
    fields: dict[str, Any],
) -> int:
    pk = _next_pk(pks, model)
    entries.append({"model": model._meta.label_lower, "pk": pk, "fields": fields})
    return pk


def _add_country(entries: list[dict[str, Any]], pks: Counter[str], name: str) -> int:
    return _append(
        entries,
        pks,
        Country,
        {"user_settings": PLACEHOLDER_SETTINGS_ID, "name": name},
    )


def _add_institutions(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    country_pk: int,
    country_uuid: UUID,
    wp4: dict[str, Any],
) -> dict[tuple[str, UUID], tuple[int, str, int]]:
    inst_map: dict[tuple[str, UUID], tuple[int, str, int]] = {}
    fr_institutions = [i for i in wp4["institution"] if i.country_id == country_uuid]
    for inst in fr_institutions:
        branch = _BRANCH_MAP[inst.branch]
        instances = _instances_for(inst, branch, wp4)
        if not instances:
            continue
        latest = max(instances, key=lambda item: item["valid_to"] or date.max)
        kind_pk = _append(
            entries,
            pks,
            InstitutionKind,
            {
                "country": country_pk,
                "institution_name": inst.name,
                "branch": branch.value,
                "size": latest["size"],
            },
        )
        _add_institution_instances(entries, pks, kind_pk, branch, instances, inst_map)
    return inst_map


def _instances_for(
    inst: Any, branch: InstitutionBranch, wp4: dict[str, Any]
) -> list[dict[str, Any]]:
    match branch:
        case InstitutionBranch.EXECUTIVE:
            return [
                {
                    "id": c.cabinet_id,
                    "type": "cabinet",
                    "label": c.name,
                    "size": c.size,
                    "valid_from": c.valid_from,
                    "valid_to": c.valid_to,
                }
                for c in wp4["cabinet"]
                if c.institution_id == inst.institution_id
            ]
        case InstitutionBranch.LEGISLATIVE:
            return [
                {
                    "id": ch.chamber_id,
                    "type": "chamber",
                    "label": f"{inst.name} ({ch.valid_from})",
                    "size": ch.size,
                    "valid_from": ch.valid_from,
                    "valid_to": ch.valid_to,
                }
                for ch in wp4["chamber"]
                if ch.institution_id == inst.institution_id
            ]
        case InstitutionBranch.JUDICIARY:
            return _judicial_instances_for(inst, wp4["court"])


def _judicial_instances_for(inst: Any, courts: list[Any]) -> list[dict[str, Any]]:
    existing = [
        {
            "id": ct.court_id,
            "type": "court",
            "label": f"{inst.name} ({ct.valid_from})",
            "size": ct.size,
            "valid_from": ct.valid_from,
            "valid_to": ct.valid_to,
        }
        for ct in courts
        if ct.institution_id == inst.institution_id
    ]
    if existing or inst.name != FRANCE_JUDICIARY_INSTITUTION:
        return existing
    return [
        {
            "id": None,
            "type": "court",
            "label": f"{inst.name} ({FRANCE_JUDICIARY_START})",
            "size": JUDICIARY_SIZES[TARGET_COUNTRY],
            "valid_from": FRANCE_JUDICIARY_START,
            "valid_to": None,
        }
    ]


def _default_payload(branch: InstitutionBranch) -> dict[str, Any]:
    match branch:
        case InstitutionBranch.EXECUTIVE:
            return CabinetPayload().model_dump(mode="json")
        case InstitutionBranch.LEGISLATIVE:
            return ChamberPayload().model_dump(mode="json")
        case InstitutionBranch.JUDICIARY:
            return CourtPayload().model_dump(mode="json")


def _add_institution_instances(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    kind_pk: int,
    branch: InstitutionBranch,
    instances: list[dict[str, Any]],
    inst_map: dict[tuple[str, UUID], tuple[int, str, int]],
) -> None:
    payload = _default_payload(branch)
    for item in instances:
        inst_pk = _append(
            entries,
            pks,
            Institution,
            {
                "kind": kind_pk,
                "label": item["label"],
                "size": item["size"],
                "payload": payload,
            },
        )
        _append(
            entries,
            pks,
            InstitutionTimeFrame,
            {
                "subject": inst_pk,
                "valid_from": _iso_dt(item["valid_from"]),
                "valid_to": _iso_dt(item["valid_to"]),
                "timelines": [PLACEHOLDER_TIMELINE_ID],
            },
        )
        if item["id"] is not None:
            inst_map[(item["type"], item["id"])] = (
                inst_pk,
                item["label"],
                item["size"],
            )


def _add_parties(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    country_pk: int,
    country_uuid: UUID,
    wp4: dict[str, Any],
) -> dict[UUID, int]:
    party_map: dict[UUID, int] = {}
    pk_by_label: dict[str, int] = {}
    for party in wp4["political_party"]:
        if party.country_id != country_uuid:
            continue
        if party.name in pk_by_label:
            party_map[party.political_party_id] = pk_by_label[party.name]
            logger.info("Merged duplicate party %r.", party.name)
            continue
        pk = _append(entries, pks, Party, {"country": country_pk, "label": party.name})
        pk_by_label[party.name] = pk
        party_map[party.political_party_id] = pk
    _add_party_positions(entries, pks, party_map, wp4["party_position"])
    return party_map


def _add_party_positions(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    party_map: dict[UUID, int],
    positions: list[Any],
) -> None:
    for pos in positions:
        party_pk = party_map.get(pos.political_party_id)
        if party_pk is None:
            continue
        pos_pk = _append(
            entries,
            pks,
            PartyPosition,
            {"party": party_pk, "chamber": None, "position": pos.position},
        )
        _append(
            entries,
            pks,
            PartyPositionTimeFrame,
            {
                "subject": pos_pk,
                "valid_from": _iso_dt(pos.valid_from),
                "valid_to": _iso_dt(pos.valid_to),
                "timelines": [PLACEHOLDER_TIMELINE_ID],
            },
        )


def _add_persons(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    country_pk: int,
    country_uuid: UUID,
    wp4: dict[str, Any],
) -> dict[UUID, int]:
    person_map: dict[UUID, int] = {}
    codes = wp4["person_codes"]
    for person in wp4["person"]:
        if person.country_id != country_uuid:
            continue
        person_pk = _append(
            entries,
            pks,
            Person,
            {
                "source_id": codes.get(person.person_id),
                "name": person.name,
                "country": country_pk,
                "dob": _iso_date(person.dob),
                "dod": _iso_date(person.dod),
            },
        )
        person_map[person.person_id] = person_pk
    return person_map


def _add_memberships(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    person_map: dict[UUID, int],
    party_map: dict[UUID, int],
    memberships: list[Any],
) -> None:
    membership_by_person: dict[UUID, int] = {}
    for item in memberships:
        person_pk = person_map.get(item.person_id)
        party_pk = party_map.get(item.political_party_id)
        if person_pk is None or party_pk is None:
            continue
        subject_pk = membership_by_person.get(item.person_id)
        if subject_pk is None:
            subject_pk = _append(entries, pks, PartyMembership, {"person": person_pk})
            membership_by_person[item.person_id] = subject_pk
        _append(
            entries,
            pks,
            PartyMembershipPeriod,
            {
                "subject": subject_pk,
                "party": party_pk,
                "valid_from": _iso_dt(item.valid_from),
                "valid_to": _iso_dt(item.valid_to),
                "timelines": [PLACEHOLDER_TIMELINE_ID],
            },
        )


def _add_offices(
    entries: list[dict[str, Any]],
    pks: Counter[str],
    person_map: dict[UUID, int],
    inst_map: dict[tuple[str, UUID], tuple[int, str, int]],
    offices: list[Any],
    conflicts_dir: Path,
) -> None:
    holding_by_person: dict[UUID, int] = {}
    spans_by_inst: dict[int, list[dict[str, Any]]] = defaultdict(list)
    inst_meta: dict[int, tuple[str, int]] = {}
    for item in offices:
        person_pk = person_map.get(item.person_id)
        inst_info = inst_map.get((item.institution_type, item.institution_instance_id))
        if person_pk is None or inst_info is None:
            continue
        inst_pk, inst_label, inst_size = inst_info
        inst_meta[inst_pk] = (inst_label, inst_size)
        subject_pk = holding_by_person.get(item.person_id)
        if subject_pk is None:
            subject_pk = _append(entries, pks, OfficeHolding, {"person": person_pk})
            holding_by_person[item.person_id] = subject_pk
        can_vote, is_full_member = classify_office_role(item.role)
        is_head = bool(item.is_head)
        _append(
            entries,
            pks,
            OfficeSpan,
            {
                "subject": subject_pk,
                "institution": inst_pk,
                "role": item.role,
                "is_head": is_head,
                "can_vote": can_vote,
                "is_full_member": is_full_member,
                "valid_from": _iso_dt(item.valid_from),
                "valid_to": _iso_dt(item.valid_to),
                "timelines": [PLACEHOLDER_TIMELINE_ID],
            },
        )
        spans_by_inst[inst_pk].append(
            {
                "person_id": str(item.person_id),
                "role": item.role,
                "is_head": is_head,
                "can_vote": can_vote,
                "is_full_member": is_full_member,
                "valid_from": item.valid_from,
                "valid_to": item.valid_to,
            }
        )
    for inst_pk, inst_spans in spans_by_inst.items():
        label, size = inst_meta[inst_pk]
        check_institution_conflicts(label, size, inst_spans, conflicts_dir)


def _write_fixture(output: Path, entries: list[dict[str, Any]]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(output, "wt", encoding="utf-8") as stream:
        json.dump(entries, stream, separators=(",", ":"), ensure_ascii=False)


def _log_summary(output: Path, entries: list[dict[str, Any]]) -> None:
    counts = Counter(entry["model"] for entry in entries)
    logger.info("Wrote %d fixture objects to %s.", len(entries), output)
    for model, count in counts.items():
        logger.info("  %s: %d", model, count)
