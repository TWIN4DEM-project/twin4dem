import pytest
from pydantic import BaseModel, ValidationError

from common.management.commands._csv import parse_csv, validate_rows


class _SampleRow(BaseModel):
    name: str
    count: int | None = None


def test_parse_csv_strips_bom_and_converts_empty_cells_to_none(tmp_path):
    csv_file = tmp_path / "sample.csv"
    csv_file.write_bytes(b"\xef\xbb\xbfname,count\nAlice,3\nBob,\n")

    rows = parse_csv(csv_file)

    assert rows == [
        {"name": "Alice", "count": "3"},
        {"name": "Bob", "count": None},
    ]


def test_validate_rows_returns_parsed_contract_models():
    rows = [{"name": "Alice", "count": "3"}, {"name": "Bob", "count": None}]

    result = validate_rows(rows, _SampleRow)

    assert result == [_SampleRow(name="Alice", count=3), _SampleRow(name="Bob")]


def test_validate_rows_raises_validation_error_on_bad_row():
    rows = [{"name": "Alice", "count": "not-an-int"}]

    with pytest.raises(ValidationError):
        validate_rows(rows, _SampleRow)
