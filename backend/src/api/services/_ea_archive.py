"""Parse and validate uploaded EA assessment ``.zip`` archives."""

import json
from typing import IO
import zipfile

from pydantic import TypeAdapter

from common.models import ExecutiveAggrandisementAssessmentSchema

_ASSESSMENT_LIST_ADAPTER = TypeAdapter(list[ExecutiveAggrandisementAssessmentSchema])
_JSON_EXTENSION = ".json"


def _collect_json_names(archive: zipfile.ZipFile) -> list[str]:
    names = [
        info.filename
        for info in archive.infolist()
        if not info.is_dir() and info.filename.lower().endswith(_JSON_EXTENSION)
    ]
    if not names:
        raise ValueError("Archive contains no JSON files.")
    return names


def _read_json_list(
    archive: zipfile.ZipFile, name: str
) -> list[ExecutiveAggrandisementAssessmentSchema]:
    payload = json.loads(archive.read(name).decode("utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"'{name}' must contain a JSON list.")
    return _ASSESSMENT_LIST_ADAPTER.validate_python(payload)


def _ensure_unique_ids(
    records: list[ExecutiveAggrandisementAssessmentSchema],
) -> None:
    seen: set[str] = set()
    for record in records:
        if record.id in seen:
            raise ValueError(f"Duplicate assessment id '{record.id}' in archive.")
        seen.add(record.id)


def _load_all_records(
    archive: zipfile.ZipFile,
) -> list[ExecutiveAggrandisementAssessmentSchema]:
    records: list[ExecutiveAggrandisementAssessmentSchema] = []
    for name in _collect_json_names(archive):
        records.extend(_read_json_list(archive, name))
    if not records:
        raise ValueError("Archive contains no EA assessments.")
    return records


def parse_ea_archive(
    uploaded_file: IO[bytes],
) -> list[ExecutiveAggrandisementAssessmentSchema]:
    """Read, validate, and chronologically sort EA assessments from a zip stream.

    .. note::
        Processes all non-directory ``.json`` members in the archive, rejecting
        malformed JSON, schema violations, empty archives, and duplicate document
        identifiers across files. Results are ordered by ``(publi_date, id)``
        ascending so simulation steps advance chronologically regardless of
        source file ordering.

    :param uploaded_file: Binary file-like object containing a ``.zip`` archive.
    :returns: Validated assessment schemas sorted chronologically.
    :raises ValueError: If the archive or any JSON entry violates expectations.
    """
    uploaded_file.seek(0)
    try:
        with zipfile.ZipFile(uploaded_file) as archive:
            records = _load_all_records(archive)
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid zip archive.") from exc
    _ensure_unique_ids(records)
    return sorted(records, key=lambda item: (item.publi_date, item.id))
