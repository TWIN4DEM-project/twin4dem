"""Idempotent baseline fixture loader with dynamic DAG foreign-key remapping."""

from collections import defaultdict
from collections.abc import Callable
from functools import wraps
import gzip
import json
import logging
from pathlib import Path
from typing import Any

from django.contrib.auth import get_user_model
from django.core import serializers
from django.core.management.base import CommandError
from django.db import DatabaseError, models, transaction

from common.models import (
    Country,
    Institution,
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
    UserSettings,
    VirtualTimeline,
)

from .._accounts import admin_username
from ._builder import DEFAULT_FIXTURE_PATH

logger = logging.getLogger(__name__)

_BATCH_SIZE = 1000

type IdMaps = dict[str, dict[int, int]]
type EntityRunner = Callable[
    [list[dict[str, Any]], UserSettings, VirtualTimeline, IdMaps], None
]

_DAG_LOADERS: list[tuple[type[models.Model], EntityRunner]] = []


def _remap_fks(model_cls: type[models.Model], **fk_targets: type[models.Model]):
    def decorator(
        fn: Callable[
            [list[dict[str, Any]], UserSettings, VirtualTimeline], list[models.Model]
        ],
    ) -> EntityRunner:
        @wraps(fn)
        def wrapper(
            entries: list[dict[str, Any]],
            user_settings: UserSettings,
            timeline: VirtualTimeline,
            id_maps: IdMaps,
        ) -> None:
            if not entries:
                return
            old_pks = [entry["pk"] for entry in entries]
            remapped = [_remap_entry(entry, fk_targets, id_maps) for entry in entries]
            created = fn(remapped, user_settings, timeline)
            label = model_cls._meta.label_lower
            id_maps[label] = {
                old_pk: obj.pk for old_pk, obj in zip(old_pks, created, strict=True)
            }
            logger.info("  %s: %d loaded", label, len(created))

        _DAG_LOADERS.append((model_cls, wrapper))
        return wrapper

    return decorator


def _remap_entry(
    entry: dict[str, Any],
    fk_targets: dict[str, type[models.Model]],
    id_maps: IdMaps,
) -> dict[str, Any]:
    fields = dict(entry["fields"])
    for field_name, target_cls in fk_targets.items():
        if (old_fk := fields.get(field_name)) is not None:
            target_map = id_maps[target_cls._meta.label_lower]
            fields[field_name] = target_map.get(old_fk, old_fk)
    return {"model": entry["model"], "pk": None, "fields": fields}


def _bulk_insert(
    model_cls: type[models.Model], entries: list[dict[str, Any]]
) -> list[models.Model]:
    objects = [d.object for d in serializers.deserialize("json", json.dumps(entries))]
    return model_cls.objects.bulk_create(objects, batch_size=_BATCH_SIZE)


def _bulk_insert_timeframes(
    model_cls: type[models.Model],
    entries: list[dict[str, Any]],
    timeline: VirtualTimeline,
) -> list[models.Model]:
    for entry in entries:
        entry["fields"]["timelines"] = [timeline.pk]
    created = _bulk_insert(model_cls, entries)
    m2m_field = model_cls._meta.get_field("timelines")
    through = model_cls.timelines.through
    owner_att = f"{m2m_field.m2m_field_name()}_id"
    target_att = f"{m2m_field.m2m_reverse_field_name()}_id"
    links = [through(**{owner_att: obj.pk, target_att: timeline.pk}) for obj in created]
    through.objects.bulk_create(links, batch_size=_BATCH_SIZE)
    return created


@_remap_fks(Country)
def _load_countries(
    entries: list[dict[str, Any]],
    user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    for entry in entries:
        entry["fields"]["user_settings"] = user_settings.pk
    return _bulk_insert(Country, entries)


@_remap_fks(InstitutionKind, country=Country)
def _load_institution_kinds(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(InstitutionKind, entries)


@_remap_fks(Institution, kind=InstitutionKind)
def _load_institutions(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(Institution, entries)


@_remap_fks(InstitutionTimeFrame, subject=Institution)
def _load_institution_timeframes(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert_timeframes(InstitutionTimeFrame, entries, timeline)


@_remap_fks(Party, country=Country)
def _load_parties(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(Party, entries)


@_remap_fks(PartyPosition, party=Party, chamber=Institution)
def _load_party_positions(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(PartyPosition, entries)


@_remap_fks(PartyPositionTimeFrame, subject=PartyPosition)
def _load_party_position_timeframes(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert_timeframes(PartyPositionTimeFrame, entries, timeline)


@_remap_fks(Person, country=Country)
def _load_persons(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(Person, entries)


@_remap_fks(PartyMembership, person=Person)
def _load_party_memberships(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(PartyMembership, entries)


@_remap_fks(PartyMembershipPeriod, subject=PartyMembership, party=Party)
def _load_party_membership_periods(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert_timeframes(PartyMembershipPeriod, entries, timeline)


@_remap_fks(OfficeHolding, person=Person)
def _load_office_holdings(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    _timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert(OfficeHolding, entries)


@_remap_fks(OfficeSpan, subject=OfficeHolding, institution=Institution)
def _load_office_spans(
    entries: list[dict[str, Any]],
    _user_settings: UserSettings,
    timeline: VirtualTimeline,
) -> list[models.Model]:
    return _bulk_insert_timeframes(OfficeSpan, entries, timeline)


def load_baseline_data(
    fixture_path: Path = DEFAULT_FIXTURE_PATH,
    *,
    user_settings: UserSettings | None = None,
) -> None:
    """Load the compressed baseline fixture idempotently into ``user_settings``.

    When ``user_settings`` is omitted, resolves the superuser's default
    :class:`common.models.UserSettings` via :func:`admin_username`. Safely
    no-ops when the target settings already contain at least one country.

    :param fixture_path: Path to the ``.json.gz`` fixture archive.
    :param user_settings: Target settings context; defaults to admin's default
        settings when ``None``.
    :raises CommandError: If the admin account, default settings, or fixture
        cannot be resolved, or if deserialization/persistence fails.
    """
    target_settings = user_settings or _resolve_admin_settings()
    if Country.objects.filter(user_settings=target_settings).exists():
        logger.info(
            "Baseline data already loaded for user_settings=%d; skipping.",
            target_settings.pk,
        )
        return
    timeline, _ = VirtualTimeline.objects.get_or_create(
        user_settings=target_settings,
        label=VirtualTimeline.DEFAULT_LABEL,
    )
    by_model = _group_by_model(_read_fixture(fixture_path))
    _apply_dag(by_model, target_settings, timeline)


def _resolve_admin_settings() -> UserSettings:
    username = admin_username()
    user = get_user_model().objects.filter(username=username).first()
    if user is None:
        raise CommandError(f"Admin user '{username}' does not exist.")
    settings_obj = UserSettings.objects.filter(
        user=user, label=UserSettings.DEFAULT_LABEL
    ).first()
    if settings_obj is None:
        raise CommandError(
            f"Default UserSettings ('{UserSettings.DEFAULT_LABEL}') not found for '{username}'."
        )
    return settings_obj


def _read_fixture(fixture_path: Path) -> list[dict[str, Any]]:
    if not fixture_path.is_file():
        raise CommandError(f"Baseline fixture '{fixture_path}' does not exist.")
    try:
        with gzip.open(fixture_path, "rt", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise CommandError(
            f"Failed to read baseline fixture '{fixture_path}': {exc}"
        ) from exc
    if not isinstance(data, list):
        raise CommandError(
            f"Baseline fixture '{fixture_path}' must contain a JSON list."
        )
    return data


def _group_by_model(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in entries:
        grouped[entry["model"]].append(entry)
    return grouped


def _apply_dag(
    by_model: dict[str, list[dict[str, Any]]],
    target_settings: UserSettings,
    timeline: VirtualTimeline,
) -> None:
    id_maps: IdMaps = defaultdict(dict)
    logger.info(
        "Loading baseline into user_settings=%d, timeline=%d.",
        target_settings.pk,
        timeline.pk,
    )
    try:
        with transaction.atomic():
            for model_cls, runner in _DAG_LOADERS:
                runner(
                    by_model.get(model_cls._meta.label_lower, []),
                    target_settings,
                    timeline,
                    id_maps,
                )
    except (DatabaseError, serializers.base.DeserializationError) as exc:
        raise CommandError(f"Failed to load baseline fixture: {exc}") from exc
