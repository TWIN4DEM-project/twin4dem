"""Read and opportunistically validate WP4 CSV files or archives."""

from contextlib import ExitStack
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID
import zipfile

from django.core.management.base import CommandError
from pydantic import BaseModel, ValidationError

from .._csv import parse_csv

logger = logging.getLogger(__name__)

_REQUIRED_CONTRACTS = ("country", "institution")

_CONTRACT_SPECS: dict[str, tuple[str, str]] = {
    "country": ("Country", "constitutional/country/country_v0_1_0.csv"),
    "institution": ("Institution", "constitutional/institution/institution_v0_1_0.csv"),
    "cabinet": ("Cabinet", "constitutional/cabinet/cabinet_v0_1_0.csv"),
    "chamber": ("Chamber", "constitutional/chamber/chamber_v0_1_0.csv"),
    "court": ("Court", "constitutional/court/court_v0_1_0.csv"),
    "political_party": (
        "PoliticalParty",
        "constitutional/political_party/political_party_v0_1_0.csv",
    ),
    "party_position": (
        "PartyPosition",
        "constitutional/party_position/party_position_v0_1_0.csv",
    ),
    "person": ("Person", "institutional/person/person_v0_1_0.csv"),
    "party_membership": (
        "PartyMembership",
        "institutional/party_membership/party_membership_v0_1_0.csv",
    ),
    "office_holding": (
        "OfficeHolding",
        "institutional/office_holding/office_holding_v0_1_0.csv",
    ),
}

_PERSON_CROSSWALK_PATH = "institutional/person/person_crosswalk_v0_1_0.csv"


def resolve_data_root(source: Path, stack: ExitStack) -> Path:
    """Locate the WP4 ``data/`` directory from a folder or ``.zip`` archive.

    When ``source`` is a ``.zip`` archive it is extracted into a temporary
    directory managed by ``stack`` so callers can read extracted files safely.

    :param source: Path to a WP4 directory or ``.zip`` repository archive.
    :param stack: Resource stack owning any temporary extraction directory.
    :returns: Directory containing ``constitutional/`` and ``institutional/``.
    :raises CommandError: If ``source`` is missing or lacks WP4 data folders.
    """
    if not source.exists():
        raise CommandError(f"Source path '{source}' does not exist.")
    if source.is_file():
        return _find_data_dir(_extract_zip(source, stack), source)
    return _find_data_dir(source, source)


def _extract_zip(archive: Path, stack: ExitStack) -> Path:
    if not zipfile.is_zipfile(archive):
        raise CommandError(f"Source file '{archive}' is not a valid zip archive.")
    temp_dir = Path(stack.enter_context(TemporaryDirectory()))
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(temp_dir)
    return temp_dir


def _find_data_dir(root: Path, original: Path) -> Path:
    candidates = [root, root / "data"]
    subdirs = [p for p in root.iterdir() if p.is_dir()]
    if len(subdirs) == 1:
        candidates.extend([subdirs[0] / "data", subdirs[0]])
    for candidate in candidates:
        if (candidate / "constitutional").is_dir():
            return candidate
    raise CommandError(
        f"Could not find 'data/constitutional' inside source '{original}'."
    )


def read_wp4_data(data_root: Path) -> dict[str, Any]:
    """Load all WP4 contract tables and the person crosswalk from ``data_root``.

    Invalid CSV rows are logged as warnings and skipped opportunistically.

    :param data_root: Directory containing ``constitutional/`` and
        ``institutional/`` folders.
    :returns: Parsed contract records keyed by contract name plus
        ``person_codes`` mapping ``person_id`` UUIDs to ``person_code`` strings.
    :raises CommandError: If ``twin4dem-data-contracts`` is unavailable or a
        required file is missing or unreadable.
    """
    contracts = _import_contracts()
    loaded: dict[str, Any] = {}
    for key, (model_name, rel_path) in _CONTRACT_SPECS.items():
        path = data_root / rel_path
        contract = getattr(contracts, model_name)
        loaded[key] = _read_contract_file(path, contract, key in _REQUIRED_CONTRACTS)
    loaded["person_codes"] = _read_person_crosswalk(data_root / _PERSON_CROSSWALK_PATH)
    return loaded


def _import_contracts():
    try:
        from twin4dem_data_contracts import models as contracts
    except ImportError as exc:
        raise CommandError(
            "twin4dem-data-contracts is required to build baseline fixtures."
        ) from exc
    return contracts


def _read_contract_file[T: BaseModel](
    path: Path, contract: type[T], required: bool
) -> list[T]:
    if not path.is_file():
        if required:
            raise CommandError(f"Required WP4 file '{path}' is missing.")
        logger.warning("%s: file is missing, skipping.", path.name)
        return []
    try:
        raw_rows = parse_csv(path)
    except UnicodeDecodeError as exc:
        raise CommandError(f"{path.name}: not a UTF-8 text file.") from exc
    return _validate_opportunistically(path.name, raw_rows, contract)


def _validate_opportunistically[T: BaseModel](
    file_name: str, rows: list[dict[str, str | None]], contract: type[T]
) -> list[T]:
    valid: list[T] = []
    for line_no, row in enumerate(rows, start=2):
        try:
            valid.append(contract.model_validate(row))
        except ValidationError as exc:
            logger.warning("%s line %d skipped: %s", file_name, line_no, exc)
    return valid


def _read_person_crosswalk(path: Path) -> dict[UUID, str]:
    if not path.is_file():
        logger.warning("%s: file is missing, source_id will be empty.", path.name)
        return {}
    codes: dict[UUID, str] = {}
    for line_no, row in enumerate(parse_csv(path), start=2):
        try:
            person_id = UUID(row["person_id"] or "")
        except ValueError:
            logger.warning("%s line %d skipped: invalid person_id.", path.name, line_no)
            continue
        if code := row.get("person_code"):
            codes[person_id] = code
    return codes
