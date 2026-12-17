"""Detect and log concurrent office-holding conflicts per institution timeframe."""

from collections import defaultdict
import csv
from datetime import date
import logging
from pathlib import Path
import re
from typing import Any

logger = logging.getLogger(__name__)

_CONFLICT_FIELDNAMES = [
    "institution_label",
    "declared_size",
    "peak_concurrent_persons",
    "peak_person_date",
    "peak_concurrent_heads",
    "peak_head_date",
    "person_id",
    "role",
    "is_head",
    "valid_from",
    "valid_to",
]


def check_institution_conflicts(
    institution_label: str,
    size: int,
    spans: list[dict[str, Any]],
    conflicts_dir: Path,
) -> None:
    """Write a conflict CSV when simultaneous active holders exceed ``size`` or 1 head.

    Only spans with ``can_vote=True`` and ``is_full_member=True`` participate,
    matching :class:`simulator.db._resolvers.OfficeSpanResolver`. Intervals are
    treated as half-open ``[valid_from, valid_to)``.

    :param institution_label: Display label of the institution timeframe.
    :param size: Declared seat capacity of the institution.
    :param spans: Raw span metadata dicts for this institution timeframe.
    :param conflicts_dir: Target directory for per-timeframe conflict CSV files.
    """
    eligible = [s for s in spans if s["can_vote"] and s["is_full_member"]]
    if not eligible:
        return
    peak_persons, person_day, peak_heads, head_day = _sweep_peaks(eligible)
    if peak_persons <= size and peak_heads <= 1:
        return
    target_day = person_day if peak_persons > size else head_day
    active = _active_on_day(eligible, target_day)
    out_path = _write_csv(
        conflicts_dir,
        institution_label,
        size,
        (peak_persons, person_day, peak_heads, head_day),
        active,
    )
    logger.warning(
        "Office conflict in '%s' (size=%d, peak_persons=%d on %s, peak_heads=%d on %s) -> %s",
        institution_label,
        size,
        peak_persons,
        person_day,
        peak_heads,
        head_day,
        out_path,
    )


def _sweep_peaks(
    spans: list[dict[str, Any]],
) -> tuple[int, date | None, int, date | None]:
    events: list[tuple[date, int, str, bool]] = []
    for span in spans:
        events.append((span["valid_from"], 1, span["person_id"], span["is_head"]))
        if span["valid_to"] is not None:
            events.append((span["valid_to"], -1, span["person_id"], span["is_head"]))
    events.sort(key=lambda item: (item[0], item[1]))
    return _scan_events(events)


def _scan_events(
    events: list[tuple[date, int, str, bool]],
) -> tuple[int, date | None, int, date | None]:
    active_persons: dict[str, int] = defaultdict(int)
    active_heads: dict[str, int] = defaultdict(int)
    peak_p, peak_p_day = 0, None
    peak_h, peak_h_day = 0, None
    for day, delta, person_id, is_head in events:
        _apply_delta(active_persons, person_id, delta)
        if is_head:
            _apply_delta(active_heads, person_id, delta)
        if len(active_persons) > peak_p:
            peak_p, peak_p_day = len(active_persons), day
        if len(active_heads) > peak_h:
            peak_h, peak_h_day = len(active_heads), day
    return peak_p, peak_p_day, peak_h, peak_h_day


def _apply_delta(counts: dict[str, int], key: str, delta: int) -> None:
    counts[key] += delta
    if counts[key] == 0:
        del counts[key]


def _active_on_day(
    spans: list[dict[str, Any]], target_day: date | None
) -> list[dict[str, Any]]:
    if target_day is None:
        return []
    return [
        span
        for span in spans
        if span["valid_from"] <= target_day
        and (span["valid_to"] is None or target_day < span["valid_to"])
    ]


def _write_csv(
    conflicts_dir: Path,
    institution_label: str,
    size: int,
    peaks: tuple[int, date | None, int, date | None],
    rows: list[dict[str, Any]],
) -> Path:
    conflicts_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", institution_label.lower()).strip("-")
    out_path = conflicts_dir / f"{slug}.csv"
    peak_persons, person_day, peak_heads, head_day = peaks
    with out_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=_CONFLICT_FIELDNAMES)
        writer.writeheader()
        for span in rows:
            writer.writerow(
                {
                    "institution_label": institution_label,
                    "declared_size": size,
                    "peak_concurrent_persons": peak_persons,
                    "peak_person_date": person_day.isoformat() if person_day else "",
                    "peak_concurrent_heads": peak_heads,
                    "peak_head_date": head_day.isoformat() if head_day else "",
                    "person_id": span["person_id"],
                    "role": span["role"] or "",
                    "is_head": span["is_head"],
                    "valid_from": span["valid_from"].isoformat(),
                    "valid_to": (
                        span["valid_to"].isoformat() if span["valid_to"] else ""
                    ),
                }
            )
    return out_path
