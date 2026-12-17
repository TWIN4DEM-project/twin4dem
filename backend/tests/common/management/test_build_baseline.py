import csv
import gzip
import json
import shutil
import zipfile
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from common.management.commands._baseline import classify_office_role


@pytest.fixture
def wp4_tree(data_dir) -> Path:
    return data_dir / "baseline"


@pytest.fixture
def wp4_copy(wp4_tree, tmp_path) -> Path:
    return shutil.copytree(wp4_tree, tmp_path / "wp4")


def _run_build(source: Path, tmp_path: Path) -> tuple[list[dict], Path]:
    output = tmp_path / "baseline.json.gz"
    conflicts = tmp_path / "conflicts"
    call_command(
        "build_baseline",
        f"--source={source}",
        f"--output={output}",
        f"--conflicts-dir={conflicts}",
    )
    with gzip.open(output, "rt", encoding="utf-8") as stream:
        return json.load(stream), conflicts


def _by_model(entries: list[dict], model: str) -> list[dict]:
    return [entry for entry in entries if entry["model"] == model]


def test_builds_france_only_fixture_from_directory(wp4_tree, tmp_path):
    entries, _ = _run_build(wp4_tree, tmp_path)

    countries = [e["fields"]["name"] for e in _by_model(entries, "common.country")]
    parties = {e["fields"]["label"] for e in _by_model(entries, "common.party")}
    assert countries == ["France"]
    assert "Fidesz" not in parties


def test_builds_fixture_from_zip_archive(wp4_tree, tmp_path):
    archive = tmp_path / "twin4dem_wp4-main.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for file_path in wp4_tree.rglob("*"):
            if file_path.is_file():
                rel = file_path.relative_to(wp4_tree)
                zf.write(file_path, arcname=Path("twin4dem_wp4-main/data") / rel)

    entries, _ = _run_build(archive, tmp_path)

    assert len(_by_model(entries, "common.person")) == 4
    assert len(_by_model(entries, "common.officespan")) == 6


def test_merges_duplicate_parties_and_preserves_positions(wp4_tree, tmp_path):
    entries, _ = _run_build(wp4_tree, tmp_path)

    parties = _by_model(entries, "common.party")
    udf = [p for p in parties if p["fields"]["label"] == "Union for French Democracy"]
    positions = _by_model(entries, "common.partyposition")
    assert len(udf) == 1
    assert sum(1 for p in positions if p["fields"]["party"] == udf[0]["pk"]) == 2


def test_adds_judiciary_boilerplate_and_skips_other_empty_institutions(
    wp4_tree, tmp_path
):
    entries, _ = _run_build(wp4_tree, tmp_path)

    kinds = {
        e["fields"]["institution_name"]: e
        for e in _by_model(entries, "common.institutionkind")
    }
    assert set(kinds) == {
        "Council of Ministers of France (Cabinet)",
        "National Assembly",
        "Constitutional Council of France",
    }
    court_kind = kinds["Constitutional Council of France"]
    assert (court_kind["fields"]["branch"], court_kind["fields"]["size"]) == (
        "judiciary",
        9,
    )


def test_links_person_source_id_from_crosswalk(wp4_tree, tmp_path):
    entries, _ = _run_build(wp4_tree, tmp_path)

    persons = {
        e["fields"]["name"]: e["fields"]["source_id"]
        for e in _by_model(entries, "common.person")
    }
    assert persons["Alice Prime"] == "FR_AN_PA1"
    assert persons["Dan Deputy"] == "FR_AN_PA4"


def test_classifies_office_roles_in_fixture(wp4_tree, tmp_path):
    entries, _ = _run_build(wp4_tree, tmp_path)

    flags_by_role = {
        e["fields"]["role"]: (e["fields"]["can_vote"], e["fields"]["is_full_member"])
        for e in _by_model(entries, "common.officespan")
    }
    assert flags_by_role["Premier ministre"] == (True, True)
    assert flags_by_role["Secrétaire d'État: Jeunesse"] == (False, False)


@pytest.mark.parametrize(
    "role,expected",
    [
        ("Premier ministre", (True, True)),
        ("Ministre: Justice", (True, True)),
        ("Ministre d'État: Intérieur", (True, True)),
        ("Garde des sceaux: Justice", (True, True)),
        ("Ministre délégué: Budget", (False, False)),
        ("Secrétaire d'État: Jeunesse", (False, False)),
        ("Haut-commissaire: Retraites", (False, False)),
        ("Député", (True, True)),
        ("Sénateur", (True, True)),
        ("Président de l'Assemblée nationale", (True, True)),
        (None, (False, False)),
    ],
)
def test_classify_office_role_mapping(role, expected):
    assert classify_office_role(role) == expected


def test_unrecognized_role_logs_warning_and_defaults_non_voting(caplog):
    result = classify_office_role("Chargé de mission")

    assert result == (False, False)
    assert "Chargé de mission" in caplog.text


def test_writes_one_conflict_csv_per_overflowed_timeframe(wp4_tree, tmp_path):
    _, conflicts = _run_build(wp4_tree, tmp_path)

    csv_files = list(conflicts.glob("*.csv"))
    assert len(csv_files) == 1
    with csv_files[0].open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 3
    assert rows[0]["declared_size"] == "2"
    assert rows[0]["peak_concurrent_persons"] == "3"


def test_logs_warning_and_skips_invalid_csv_row(wp4_copy, tmp_path, caplog):
    person_csv = wp4_copy / "institutional" / "person" / "person_v0_1_0.csv"
    person_csv.write_text(
        person_csv.read_text(encoding="utf-8")
        + "not-a-uuid,Bad Person,c9b317fe-337d-52f1-8ea3-cf68f07d6418,,,,2026-12-10T00:00:00+01:00\n",
        encoding="utf-8",
    )

    entries, _ = _run_build(wp4_copy, tmp_path)

    assert len(_by_model(entries, "common.person")) == 4
    assert "person_v0_1_0.csv" in caplog.text


def test_missing_source_raises_command_error(tmp_path):
    with pytest.raises(CommandError, match="does not exist"):
        _run_build(tmp_path / "missing", tmp_path)


def test_missing_france_raises_command_error(wp4_copy, tmp_path):
    country_csv = wp4_copy / "constitutional" / "country" / "country_v0_1_0.csv"
    lines = country_csv.read_text(encoding="utf-8").splitlines()
    country_csv.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")

    with pytest.raises(CommandError, match="France"):
        _run_build(wp4_copy, tmp_path)


def test_invalid_zip_and_missing_required_file_raise_command_error(wp4_copy, tmp_path):
    bad_zip = tmp_path / "not-a-zip.zip"
    bad_zip.write_text("not a zip", encoding="utf-8")
    with pytest.raises(CommandError, match="valid zip archive"):
        _run_build(bad_zip, tmp_path)

    (wp4_copy / "constitutional" / "country" / "country_v0_1_0.csv").unlink()
    with pytest.raises(CommandError, match="Required WP4 file"):
        _run_build(wp4_copy, tmp_path)


def test_missing_crosswalk_and_dangling_links_build_cleanly(wp4_copy, tmp_path, caplog):
    (wp4_copy / "institutional" / "person" / "person_crosswalk_v0_1_0.csv").unlink()
    membership_csv = (
        wp4_copy / "institutional" / "party_membership" / "party_membership_v0_1_0.csv"
    )
    membership_csv.write_text(
        membership_csv.read_text(encoding="utf-8")
        + "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeee9,dddddddd-dddd-4ddd-8ddd-dddddddddd99,aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1,2015-01-01,,test,2026-12-11T00:00:00+01:00\n",
        encoding="utf-8",
    )

    entries, _ = _run_build(wp4_copy, tmp_path)

    assert all(
        p["fields"]["source_id"] is None for p in _by_model(entries, "common.person")
    )
    assert len(_by_model(entries, "common.partymembershipperiod")) == 2
    assert "person_crosswalk_v0_1_0.csv" in caplog.text


def test_flags_multiple_concurrent_heads_when_within_size(wp4_copy, tmp_path):
    office_csv = (
        wp4_copy / "institutional" / "office_holding" / "office_holding_v0_1_0.csv"
    )
    rows = office_csv.read_text(encoding="utf-8").splitlines()
    rows[2] = rows[2].replace(",FALSE,", ",TRUE,")
    office_csv.write_text("\n".join(rows) + "\n", encoding="utf-8")

    _, conflicts = _run_build(wp4_copy, tmp_path)

    assert (conflicts / "test-government.csv").is_file()
