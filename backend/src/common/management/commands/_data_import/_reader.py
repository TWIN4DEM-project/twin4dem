import logging
from pathlib import Path

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails
from twin4dem_data_contracts.models import (
    Cabinet,
    Chamber,
    Country,
    Court,
    Institution,
    OfficeHolding,
    PartyLeadership,
    PartyMembership,
    PartyPosition,
    Person,
    PoliticalParty,
)

from .._csv import parse_csv, validate_rows
from ._exceptions import DataImportError

logger = logging.getLogger(__name__)

CONTRACT_FILES: dict[str, type[BaseModel]] = {
    "country.csv": Country,
    "institution.csv": Institution,
    "cabinet.csv": Cabinet,
    "chamber.csv": Chamber,
    "court.csv": Court,
    "political-party.csv": PoliticalParty,
    "party-position.csv": PartyPosition,
    "person.csv": Person,
    "party-membership.csv": PartyMembership,
    "party-leadership.csv": PartyLeadership,
    "office-holding.csv": OfficeHolding,
}
REQUIRED_FILES = frozenset({"country.csv", "institution.csv"})


def read_records(folders: list[Path]) -> dict[type[BaseModel], list[BaseModel]]:
    """
    The records of the contract files of `folders`, per contract. Each file is
    parsed and its rows validated against its contract. A missing optional
    file has no records and logs a warning.

    Raises a DataImportError at the first file with a problem, or that is in
    more than one folder.
    """
    records: dict[type[BaseModel], list[BaseModel]] = {}
    for file_name, contract in CONTRACT_FILES.items():
        copies = [path for folder in folders if (path := folder / file_name).is_file()]
        if len(copies) > 1:
            raise DataImportError(f"{file_name}: found in more than one folder.")
        if copies:
            try:
                records[contract] = validate_rows(parse_csv(copies[0]), contract)
            except ValidationError as e:
                raise DataImportError(
                    *(f"{file_name} {_describe(error)}" for error in e.errors())
                )
            except UnicodeDecodeError:
                raise DataImportError(f"{file_name}: not a UTF-8 text file.")
        elif file_name in REQUIRED_FILES:
            raise DataImportError(f"{file_name}: required file is missing.")
        else:
            logger.warning(f"{file_name}: file is missing, nothing imported from it.")
            records[contract] = []
    return records


def _describe(error: ErrorDetails) -> str:
    index, *field = error["loc"]
    return f"line {index + 2}: {'.'.join(map(str, field))}: {error['msg']}"
