from datetime import date
import io
import json
import zipfile

import pytest

from api.services._ea_archive import parse_ea_archive


def _record(
    doc_id: str,
    publi_date: str,
    *,
    act_type: str = "LOI",
    norm_score: float = 0.5,
) -> dict:
    return {
        "id": doc_id,
        "title": f"Act {doc_id}",
        "publi_date": publi_date,
        "act_type": act_type,
        "norm_score": norm_score,
        "source_system": "wp3_legifrance",
        "record_updated_at": "2026-12-04T00:00:00Z",
    }


def _make_zip(entries: dict[str, bytes | str]) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    buf.seek(0)
    return buf


def test_parse_ea_archive_sorts_records_from_multiple_files_chronologically():
    archive = _make_zip(
        {
            "FR/LOI.json": json.dumps(
                [
                    _record("DOC-B", "2022-05-10", norm_score=1.0),
                    _record("DOC-A", "2020-01-15", norm_score=0.2),
                ]
            ),
            "FR/DECRET.json": json.dumps(
                [_record("DOC-C", "2020-01-15", act_type="DECRET", norm_score=0.8)]
            ),
        }
    )

    parsed = parse_ea_archive(archive)

    assert [(r.id, r.publi_date) for r in parsed] == [
        ("DOC-A", date(2020, 1, 15)),
        ("DOC-C", date(2020, 1, 15)),
        ("DOC-B", date(2022, 5, 10)),
    ]


def test_parse_ea_archive_ignores_non_json_and_directory_entries():
    archive = _make_zip(
        {
            "FR/": "",
            "FR/README.txt": "ignored",
            "FR/LOI.json": json.dumps([_record("DOC-1", "2021-03-01")]),
        }
    )

    parsed = parse_ea_archive(archive)

    assert [r.id for r in parsed] == ["DOC-1"]


def test_parse_ea_archive_rejects_non_zip_payload():
    with pytest.raises(ValueError, match="valid zip"):
        parse_ea_archive(io.BytesIO(b"not a zip archive"))


def test_parse_ea_archive_rejects_empty_zip():
    archive = _make_zip({"FR/": ""})

    with pytest.raises(ValueError, match="no JSON files"):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_zip_without_json_files():
    archive = _make_zip({"FR/readme.txt": "hello"})

    with pytest.raises(ValueError, match="no JSON files"):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_invalid_utf8():
    archive = _make_zip({"FR/bad.json": b"\xff\xfe"})

    with pytest.raises(UnicodeDecodeError):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_invalid_json():
    archive = _make_zip({"FR/bad.json": "{not valid json"})

    with pytest.raises(json.JSONDecodeError):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_non_list_json_root():
    archive = _make_zip({"FR/bad.json": json.dumps({"id": "DOC-1"})})

    with pytest.raises(ValueError, match="JSON list"):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_empty_assessment_list():
    archive = _make_zip({"FR/empty.json": "[]"})

    with pytest.raises(ValueError, match="no EA assessments"):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_schema_invalid_record():
    archive = _make_zip({"FR/bad.json": json.dumps([{"id": "DOC-1"}])})

    with pytest.raises(ValueError):
        parse_ea_archive(archive)


def test_parse_ea_archive_rejects_duplicate_ids_across_files():
    archive = _make_zip(
        {
            "FR/a.json": json.dumps([_record("DUP-1", "2020-01-01")]),
            "FR/b.json": json.dumps([_record("DUP-1", "2021-01-01")]),
        }
    )

    with pytest.raises(ValueError, match="Duplicate assessment id"):
        parse_ea_archive(archive)
