import csv
import shutil
from datetime import date
from io import StringIO
from pathlib import Path
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from common.models import (
    Country,
    Institution,
    InstitutionKind,
    Party,
    PartyPosition,
    UserSettings,
    VirtualTimeline,
)

pytestmark = pytest.mark.django_db

PASSWORD = "importer-password"
LOGIN = ("--username=importer", f"--password={PASSWORD}")
RED_FIRST_POSITION = "b0000000-0000-4000-8000-000000000001"
TESTLAND_INSTITUTIONS = {
    ("executive", "Government", "Cabinet A", 12, date(2015, 1, 1), date(2020, 1, 1)),
    ("executive", "Government", "Cabinet B", 15, date(2020, 1, 1), date(2024, 1, 1)),
    (
        "legislative",
        "Parliament",
        "Parliament (2015-03-01)",
        90,
        date(2015, 3, 1),
        date(2020, 3, 1),
    ),
    (
        "legislative",
        "Parliament",
        "Parliament (2020-03-01)",
        100,
        date(2020, 3, 1),
        None,
    ),
    (
        "judiciary",
        "Constitutional Court",
        "Constitutional Court (2010-01-01)",
        9,
        date(2010, 1, 1),
        None,
    ),
}
TESTLAND_KIND_SIZES = {
    ("Government", 15),
    ("Parliament", 100),
    ("Constitutional Court", 9),
}
TESTLAND_POSITIONS = {
    ("Red", "opposition", None, date(2015, 1, 1), date(2020, 1, 1)),
    ("Red", "majority", None, date(2020, 1, 1), None),
    ("Blue", "majority", None, date(2015, 1, 1), date(2020, 1, 1)),
    ("Blue", "opposition", None, date(2020, 1, 1), None),
    ("Grey", "opposition", None, date(2015, 1, 1), date(2019, 6, 1)),
}


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    """The default hasher takes about a second for each password and login."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def importer(django_user_model):
    return django_user_model.objects.create_superuser(
        username="importer", password=PASSWORD
    )


@pytest.fixture
def testland(data_dir) -> Path:
    return data_dir / "constitutional" / "testland"


@pytest.fixture
def testland_copy(testland, tmp_path) -> Path:
    """A copy of Testland that a test can edit."""
    return shutil.copytree(testland, tmp_path / "testland")


def run(source: Path, *args: Path | str) -> str:
    out = StringIO()
    call_command("import_data", str(source), *map(str, args), stdout=out)
    return out.getvalue()


def run_import(source: Path, *args: Path | str) -> str:
    """Import `source`, and any later folders in `args`, as the importer."""
    return run(source, *args, *LOGIN)


def fail_import(source: Path, *args: Path | str) -> None:
    """Import `source`, which must fail. The reason is in the log."""
    with pytest.raises(CommandError, match="Import failed, nothing was saved."):
        run_import(source, *args)


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def matches(row: dict[str, str], where: dict[str, str]) -> bool:
    return all(row[column] == value for column, value in where.items())


def edit_rows(path: Path, where: dict[str, str], **changes: str) -> None:
    """Change the cells of the rows of a CSV file that have the values of `where`."""
    rows = read_rows(path)
    assert any(matches(row, where) for row in rows), f"{path.name}: no row {where}"
    write_rows(
        path, [{**row, **changes} if matches(row, where) else row for row in rows]
    )


def add_row(path: Path, where: dict[str, str], **changes: str) -> None:
    """Add to a CSV file a copy of the row with the values of `where`, changed."""
    rows = read_rows(path)
    [row] = [row for row in rows if matches(row, where)]
    write_rows(path, [*rows, {**row, **changes}])


def reverse_rows(path: Path) -> None:
    write_rows(path, read_rows(path)[::-1])


def add_senate(folder: Path, size: str) -> None:
    """Add a second legislative institution, Senate, with a chamber from 2020."""
    senate_id = str(uuid4())
    add_row(
        folder / "institution.csv",
        {"name": "Parliament"},
        institution_id=senate_id,
        name="Senate",
    )
    add_row(
        folder / "chamber.csv",
        {"size": "100"},
        chamber_id=str(uuid4()),
        institution_id=senate_id,
        size=size,
    )


def default_settings(user) -> UserSettings:
    return UserSettings.objects.get(user=user, label="default")


def default_timeline(user) -> VirtualTimeline:
    return default_settings(user).timelines.get(label="default")


def create_testland(user) -> Country:
    return Country.objects.create(user_settings=default_settings(user), name="Testland")


def institutions(user) -> set[tuple]:
    """(branch, kind, label, size, start, end) of each institution saved for `user`."""
    return set(
        Institution.objects.filter(kind__country__user_settings__user=user).values_list(
            "kind__branch",
            "kind__institution_name",
            "label",
            "size",
            "time_frames__valid_from__date",
            "time_frames__valid_to__date",
        )
    )


def kind_sizes(user) -> set[tuple]:
    return set(
        InstitutionKind.objects.filter(country__user_settings__user=user).values_list(
            "institution_name", "size"
        )
    )


def parties(user) -> set[str]:
    return set(
        Party.objects.filter(country__user_settings__user=user).values_list(
            "label", flat=True
        )
    )


def positions(user) -> set[tuple]:
    """(party, position, chamber, start, end) of each position saved for `user`."""
    return set(
        PartyPosition.objects.filter(
            party__country__user_settings__user=user
        ).values_list(
            "party__label",
            "position",
            "chamber__label",
            "time_frames__valid_from__date",
            "time_frames__valid_to__date",
        )
    )


def frame_timelines(user) -> set[int | None]:
    """
    The timelines linked to the time frames of the institutions and positions
    saved for `user`, where None stands for a time frame on all timelines.
    """
    institution_links = Institution.objects.filter(
        kind__country__user_settings__user=user
    ).values_list("time_frames__timelines", flat=True)
    position_links = PartyPosition.objects.filter(
        party__country__user_settings__user=user
    ).values_list("time_frames__timelines", flat=True)
    return set(institution_links) | set(position_links)


def record_counts() -> list[int]:
    """How many records there are of each model that the import saves."""
    imported = (
        UserSettings,
        Country,
        InstitutionKind,
        Institution,
        Party,
        PartyPosition,
    )
    return [model.objects.count() for model in imported]


# What is imported


def test_imports_the_country_into_the_default_settings(testland, importer):
    run_import(testland)

    countries = default_settings(importer).countries.all()
    assert [country.name for country in countries] == ["Testland"]


def test_user_without_default_settings_is_an_error(testland, importer, caplog):
    UserSettings.objects.filter(user=importer).update(label="Netherlands")

    fail_import(testland)

    assert "settings 'default' not found." in caplog.text


def test_every_time_frame_is_on_the_default_timeline_only(testland, importer):
    # a time frame without a timeline would also be on "alt"
    VirtualTimeline.objects.create(
        user_settings=default_settings(importer), label="alt"
    )

    run_import(testland)

    assert frame_timelines(importer) == {default_timeline(importer).id}


def test_settings_without_a_default_timeline_is_an_error(testland, importer, caplog):
    default_settings(importer).timelines.update(label="alt")
    counts = record_counts()

    fail_import(testland)

    assert record_counts() == counts
    assert "timeline 'default' not found." in caplog.text


def test_imports_on_the_timeline_given(testland, importer):
    alt = VirtualTimeline.objects.create(
        user_settings=default_settings(importer), label="alt"
    )

    out = run_import(testland, "--timeline=alt")

    assert frame_timelines(importer) == {alt.id}
    assert "on the timeline 'alt'." in out


def test_unknown_timeline_is_an_error(testland, importer, caplog):
    counts = record_counts()

    fail_import(testland, "--timeline=alt")

    assert record_counts() == counts
    assert "timeline 'alt' not found." in caplog.text


def test_timeline_of_another_user_is_not_used(
    testland, importer, django_user_model, caplog
):
    other = django_user_model.objects.create_user("other")
    VirtualTimeline.objects.create(user_settings=default_settings(other), label="alt")

    fail_import(testland, "--timeline=alt")

    assert "timeline 'alt' not found." in caplog.text


def test_timeline_of_other_settings_of_the_importer_is_not_used(
    testland, importer, caplog
):
    netherlands = UserSettings.objects.create(user=importer, label="Netherlands")
    VirtualTimeline.objects.create(user_settings=netherlands, label="alt")

    fail_import(testland, "--timeline=alt")

    assert "timeline 'alt' not found." in caplog.text


def test_imports_every_institution_record_with_its_time_frame(testland, importer):
    run_import(testland)

    assert institutions(importer) == TESTLAND_INSTITUTIONS


def test_each_kind_gets_the_size_of_its_most_recent_record(testland, importer):
    # Cabinet A has 12 members and Cabinet B 15, the parliament had 90 seats
    # and then 100
    run_import(testland)

    assert kind_sizes(importer) == TESTLAND_KIND_SIZES


def test_imports_every_party_with_all_its_positions(testland, importer):
    # Green never had a position, Grey was dissolved in 2019
    run_import(testland)

    assert parties(importer) == {"Red", "Blue", "Green", "Grey"}
    assert positions(importer) == TESTLAND_POSITIONS


def test_every_country_goes_into_the_same_settings(testland_copy, importer):
    add_row(
        testland_copy / "country.csv",
        {"name": "Testland"},
        country_id=str(uuid4()),
        name="Otherland",
    )

    run_import(testland_copy)

    names = default_settings(importer).countries.values_list("name", flat=True)
    assert set(names) == {"Testland", "Otherland"}
    otherland = Country.objects.get(user_settings__user=importer, name="Otherland")
    assert not otherland.institution_kinds.exists()
    assert not otherland.parties.exists()


# Which records are taken


def test_order_of_the_rows_does_not_matter(testland_copy, importer):
    reverse_rows(testland_copy / "cabinet.csv")
    reverse_rows(testland_copy / "chamber.csv")
    reverse_rows(testland_copy / "party-position.csv")

    run_import(testland_copy)

    assert institutions(importer) == TESTLAND_INSTITUTIONS
    assert kind_sizes(importer) == TESTLAND_KIND_SIZES
    assert positions(importer) == TESTLAND_POSITIONS


def test_institution_without_records_is_not_imported(testland_copy, importer):
    add_row(
        testland_copy / "institution.csv",
        {"name": "Parliament"},
        institution_id=str(uuid4()),
        name="Senate",
    )

    run_import(testland_copy)

    assert kind_sizes(importer) == TESTLAND_KIND_SIZES
    assert institutions(importer) == TESTLAND_INSTITUTIONS


def test_every_chamber_is_imported_and_positions_are_not_copied_into_it(
    testland_copy, importer
):
    add_senate(testland_copy, size="50")

    run_import(testland_copy)

    senate = (
        "legislative",
        "Senate",
        "Senate (2020-03-01)",
        50,
        date(2020, 3, 1),
        None,
    )
    assert senate in institutions(importer)
    assert positions(importer) == TESTLAND_POSITIONS


# Running it again


def test_second_run_adds_nothing(testland, importer):
    run_import(testland)
    counts = record_counts()

    run_import(testland)

    assert record_counts() == counts


def test_positions_already_saved_are_kept_and_the_new_ones_added(
    testland, testland_copy, importer
):
    path = testland_copy / "party-position.csv"
    first = [r for r in read_rows(path) if r["party_position_id"] == RED_FIRST_POSITION]
    write_rows(path, first)
    run_import(testland_copy)

    run_import(testland)

    assert positions(importer) == TESTLAND_POSITIONS


def test_position_without_a_start_date_is_not_added_again(testland_copy, importer):
    edit_rows(
        testland_copy / "party-position.csv",
        {"party_position_id": RED_FIRST_POSITION},
        valid_from="",
    )
    run_import(testland_copy)
    counts = record_counts()

    run_import(testland_copy)

    assert record_counts() == counts


def test_reports_how_many_records_it_created(testland, importer):
    first = run_import(testland)
    second = run_import(testland)

    assert "institution: 5 created" in first
    assert "party: 4 created" in first
    assert "party-position: 5 created" in first
    assert "Nothing created." in second


def test_existing_records_are_kept_and_the_rest_added(testland, importer):
    country = create_testland(importer)
    Party.objects.create(country=country, label="Red")

    run_import(testland)

    assert default_settings(importer).countries.count() == 1
    assert sorted(country.parties.values_list("label", flat=True)) == [
        "Blue",
        "Green",
        "Grey",
        "Red",
    ]
    assert positions(importer) == TESTLAND_POSITIONS


def test_records_of_another_user_are_not_reused(testland, importer, django_user_model):
    other_testland = create_testland(django_user_model.objects.create_user("other"))
    Party.objects.create(country=other_testland, label="Red")

    run_import(testland)

    assert parties(importer) == {"Red", "Blue", "Green", "Grey"}
    assert list(other_testland.parties.values_list("label", flat=True)) == ["Red"]


# Several folders


def test_file_in_more_than_one_folder_is_an_error(testland, importer, tmp_path, caplog):
    shutil.copy(testland / "chamber.csv", tmp_path)

    fail_import(testland, tmp_path)

    assert "chamber.csv: found in more than one folder." in caplog.text


def test_files_are_combined_from_all_folders(testland_copy, importer, tmp_path):
    later = tmp_path / "later"
    later.mkdir()
    for file_name in ("country.csv", "political-party.csv", "party-position.csv"):
        shutil.move(testland_copy / file_name, later)

    run_import(testland_copy, later)

    assert institutions(importer) == TESTLAND_INSTITUTIONS
    assert positions(importer) == TESTLAND_POSITIONS


# Missing files


def test_missing_court_imports_the_rest_and_warns(testland_copy, importer, caplog):
    (testland_copy / "court.csv").unlink()

    run_import(testland_copy)

    assert {branch for branch, *_ in institutions(importer)} == {
        "executive",
        "legislative",
    }
    assert "court.csv: file is missing" in caplog.text


@pytest.mark.parametrize(
    "file_name",
    [
        "cabinet.csv",
        "chamber.csv",
        "court.csv",
        "political-party.csv",
        "party-position.csv",
    ],
)
def test_missing_optional_file_is_a_warning(testland_copy, importer, caplog, file_name):
    (testland_copy / file_name).unlink()

    run_import(testland_copy)

    assert f"{file_name}: file is missing, nothing imported from it." in caplog.text


def test_without_a_chamber_positions_are_still_imported(testland_copy, importer):
    (testland_copy / "chamber.csv").unlink()

    run_import(testland_copy)

    assert positions(importer) == TESTLAND_POSITIONS


@pytest.mark.parametrize("file_name", ["country.csv", "institution.csv"])
def test_missing_required_file_is_an_error(testland_copy, importer, caplog, file_name):
    (testland_copy / file_name).unlink()

    fail_import(testland_copy)

    assert f"{file_name}: required file is missing." in caplog.text


# File format


def test_byte_order_mark_is_accepted(testland_copy, importer):
    path = testland_copy / "country.csv"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())

    run_import(testland_copy)

    assert default_settings(importer).countries.filter(name="Testland").exists()


def test_non_utf8_file_is_an_error(testland_copy, importer, caplog):
    path = testland_copy / "country.csv"
    path.write_bytes(
        path.read_bytes().replace(b"Testland", "Testländ".encode("latin-1"))
    )

    fail_import(testland_copy)

    assert "country.csv: not a UTF-8 text file." in caplog.text


# Invalid data


@pytest.mark.parametrize(
    "file_name,where,changes,problem",
    [
        (
            "cabinet.csv",
            {"name": "Cabinet B"},
            {"size": "abc"},
            "cabinet.csv line 3: size:",
        ),
        (
            "country.csv",
            {"name": "Testland"},
            {"name": ""},
            "country.csv line 2: name:",
        ),
        (
            "party-position.csv",
            {"party_position_id": RED_FIRST_POSITION},
            {"position": "coalition"},
            "party-position.csv line 2: position:",
        ),
    ],
    ids=["wrong type", "missing value", "unknown choice"],
)
def test_invalid_value_is_an_error_and_nothing_is_saved(
    testland_copy, importer, caplog, file_name, where, changes, problem
):
    edit_rows(testland_copy / file_name, where, **changes)
    counts = record_counts()

    fail_import(testland_copy)

    assert problem in caplog.text
    assert record_counts() == counts


def test_record_rejected_by_the_api_rolls_back_the_whole_import(
    testland_copy, importer, caplog
):
    # the contract accepts the name, the API's 255-character party label does
    # not; Blue comes after Red, so records were already saved when it fails
    edit_rows(testland_copy / "political-party.csv", {"name": "Blue"}, name="B" * 256)
    counts = record_counts()

    fail_import(testland_copy)

    assert f"party '{'B' * 256}' of Testland" in caplog.text
    assert "no more than 255 characters" in caplog.text
    assert record_counts() == counts


def test_party_named_twice_in_the_file_is_imported_once(testland_copy, importer):
    add_row(
        testland_copy / "political-party.csv",
        {"name": "Green"},
        political_party_id=str(uuid4()),
    )

    run_import(testland_copy)

    assert parties(importer) == {"Red", "Blue", "Green", "Grey"}


def test_user_without_permissions_is_refused(testland, django_user_model, caplog):
    django_user_model.objects.create_user("viewer", password=PASSWORD)
    counts = record_counts()

    with pytest.raises(CommandError, match="Import failed, nothing was saved."):
        run(testland, "--username=viewer", f"--password={PASSWORD}")

    assert "You do not have permission to perform this action." in caplog.text
    assert record_counts() == counts


# Command arguments


@pytest.mark.parametrize(
    "username,password", [("nobody", PASSWORD), ("importer", "wrong")]
)
def test_wrong_username_or_password_is_an_error(
    testland, importer, caplog, username, password
):
    with pytest.raises(CommandError, match="Import failed, nothing was saved."):
        run(testland, f"--username={username}", f"--password={password}")

    assert "Invalid username or password." in caplog.text


def test_password_is_asked_when_not_given(testland, importer, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt: PASSWORD)

    run(testland, "--username=importer")

    assert parties(importer) == {"Red", "Blue", "Green", "Grey"}


@pytest.mark.parametrize("name", ["nowhere", "country.csv"])  # missing, a file
def test_every_source_must_be_an_existing_folder(testland, importer, name):
    with pytest.raises(CommandError, match="does not exist or is not a folder"):
        run(testland, testland / name, "--username=importer")
