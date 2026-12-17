import gzip
import json
import sys
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from common.management.commands._baseline import load_baseline_data
from common.models import (
    Country,
    Institution,
    InstitutionKind,
    OfficeSpan,
    Party,
    PartyMembershipPeriod,
    PartyPosition,
    Person,
    UserSettings,
    VirtualTimeline,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def baseline_fixture(data_dir, tmp_path) -> Path:
    output = tmp_path / "baseline.json.gz"
    conflicts = tmp_path / "conflicts"
    call_command(
        "build_baseline",
        f"--source={data_dir / 'baseline'}",
        f"--output={output}",
        f"--conflicts-dir={conflicts}",
    )
    return output


@pytest.fixture
def admin_user_non_first(django_user_model):
    django_user_model.objects.create_user("earlier_user")
    return django_user_model.objects.create_superuser("admin", password="pw")


def test_loads_baseline_for_admin_with_non_one_ids(
    admin_user_non_first, baseline_fixture
):
    admin_settings = UserSettings.objects.get(
        user=admin_user_non_first, label=UserSettings.DEFAULT_LABEL
    )
    admin_timeline = admin_settings.timelines.get(label=VirtualTimeline.DEFAULT_LABEL)
    assert admin_settings.id > 1 and admin_timeline.id > 1

    call_command("load_baseline", f"--fixture={baseline_fixture}")

    france = Country.objects.get(user_settings=admin_settings, name="France")
    assert france.institution_kinds.count() == 3
    assert Institution.objects.filter(kind__country=france).count() == 3
    assert Party.objects.filter(country=france).count() == 2
    assert PartyPosition.objects.filter(party__country=france).count() == 3
    assert Person.objects.filter(country=france).count() == 4
    assert PartyMembershipPeriod.objects.filter(party__country=france).count() == 2
    assert OfficeSpan.objects.filter(institution__kind__country=france).count() == 6
    assert set(
        OfficeSpan.objects.filter(institution__kind__country=france).values_list(
            "timelines", flat=True
        )
    ) == {admin_timeline.id}


def test_second_run_is_idempotent_noop(admin_user_non_first, baseline_fixture, caplog):
    call_command("load_baseline", f"--fixture={baseline_fixture}")
    counts = (
        Country.objects.count(),
        Person.objects.count(),
        OfficeSpan.objects.count(),
    )

    call_command("load_baseline", f"--fixture={baseline_fixture}")

    assert (
        Country.objects.count(),
        Person.objects.count(),
        OfficeSpan.objects.count(),
    ) == counts
    assert "already" in caplog.text.lower()


def test_extension_point_loads_independently_for_second_user_settings(
    admin_user_non_first, django_user_model, baseline_fixture
):
    other_user = django_user_model.objects.create_user("regular_user")
    other_settings = UserSettings.objects.get(user=other_user)

    call_command("load_baseline", f"--fixture={baseline_fixture}")
    load_baseline_data(baseline_fixture, user_settings=other_settings)

    assert Country.objects.filter(name="France").count() == 2
    assert Person.objects.filter(source_id="FR_AN_PA1").count() == 2
    assert (
        OfficeSpan.objects.filter(
            institution__kind__country__user_settings=other_settings, can_vote=False
        ).count()
        == 1
    )


def test_remaps_fks_when_existing_rows_occupy_initial_pks(
    admin_user_non_first, django_user_model, baseline_fixture
):
    other = django_user_model.objects.create_user("preexisting")
    other_country = Country.objects.create(
        user_settings=UserSettings.objects.get(user=other), name="Other"
    )
    InstitutionKind.objects.create(
        country=other_country, institution_name="K", branch="executive", size=1
    )
    Party.objects.create(country=other_country, label="P")
    Person.objects.create(country=other_country, name="Existing")

    call_command("load_baseline", f"--fixture={baseline_fixture}")

    france = Country.objects.get(name="France")
    assert france.id > other_country.id
    spans = OfficeSpan.objects.filter(institution__kind__country=france)
    assert spans.count() == 6
    assert all(span.subject.person.country_id == france.id for span in spans)


def test_missing_admin_user_raises_command_error(baseline_fixture, django_user_model):
    django_user_model.objects.filter(username="admin").delete()

    with pytest.raises(CommandError, match="admin"):
        call_command("load_baseline", f"--fixture={baseline_fixture}")


def test_missing_default_user_settings_raises_command_error(
    admin_user_non_first, baseline_fixture
):
    UserSettings.objects.filter(user=admin_user_non_first).update(label="custom")

    with pytest.raises(CommandError, match="default"):
        call_command("load_baseline", f"--fixture={baseline_fixture}")


def test_missing_fixture_file_raises_command_error(admin_user_non_first, tmp_path):
    with pytest.raises(CommandError, match="does not exist"):
        call_command("load_baseline", f"--fixture={tmp_path / 'missing.json.gz'}")


def test_invalid_fixture_rolls_back_transaction(
    admin_user_non_first, baseline_fixture, tmp_path
):
    with gzip.open(baseline_fixture, "rt", encoding="utf-8") as stream:
        entries = json.load(stream)
    entries.append(
        {"model": "common.person", "pk": 999, "fields": {"country": 1, "name": None}}
    )
    broken = tmp_path / "broken.json.gz"
    with gzip.open(broken, "wt", encoding="utf-8") as stream:
        json.dump(entries, stream)
    before = Country.objects.count()

    with pytest.raises(CommandError):
        call_command("load_baseline", f"--fixture={broken}")

    assert Country.objects.count() == before


def test_load_baseline_works_without_data_contracts(
    admin_user_non_first, baseline_fixture, monkeypatch
):
    monkeypatch.setitem(sys.modules, "twin4dem_data_contracts", None)
    monkeypatch.setitem(sys.modules, "twin4dem_data_contracts.models", None)

    call_command("load_baseline", f"--fixture={baseline_fixture}")

    assert Country.objects.filter(name="France").exists()
