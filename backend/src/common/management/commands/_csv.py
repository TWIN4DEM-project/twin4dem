"""Shared CSV parsing and Pydantic contract validation helpers."""

import csv
from pathlib import Path

from pydantic import BaseModel, TypeAdapter


def parse_csv(path: Path) -> list[dict[str, str | None]]:
    """Read a UTF-8 CSV file, normalizing empty cells to ``None``.

    Strips a leading UTF-8 BOM if present so spreadsheet-exported files parse
    without corrupting the first column name.

    :param path: Path to the CSV file to read.
    :returns: Rows as column-to-value mappings with empty cells as ``None``.
    :raises UnicodeDecodeError: If ``path`` is not valid UTF-8 text.
    """
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return [
            {column: cell or None for column, cell in line.items()}
            for line in csv.DictReader(stream)
        ]


def validate_rows[T: BaseModel](
    rows: list[dict[str, str | None]], contract: type[T]
) -> list[T]:
    """Validate raw CSV row mappings against a Pydantic contract model.

    :param rows: Raw row dictionaries, typically from :func:`parse_csv`.
    :param contract: Pydantic model class describing a single row.
    :returns: Validated model instances in input order.
    :raises pydantic.ValidationError: If any row fails contract validation.
    """
    return TypeAdapter(list[contract]).validate_python(rows)
