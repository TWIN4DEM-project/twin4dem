from io import StringIO

import pytest
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError

from common.models import UserSettings

pytestmark = pytest.mark.django_db

USERNAME = "admin"
PASSWORD = "admin-password"
NEW_PASSWORD = "new-admin-password"
OLD_PASSWORD = "old-admin-password"
ENV_USERNAME = "TWIN4DEM_BACKEND_ADMIN_USERNAME"
ENV_EMAIL = "TWIN4DEM_BACKEND_ADMIN_EMAIL"
ENV_PASSWORD = "TWIN4DEM_BACKEND_ADMIN_PASSWORD"
STAFF_GROUP_NAME = "twin4dem-users"


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    """The default hasher takes about a second for each password and login."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def admin_password(monkeypatch) -> str:
    monkeypatch.setenv(ENV_PASSWORD, PASSWORD)
    return PASSWORD


@pytest.fixture
def existing_admin(admin_password, django_user_model):
    return django_user_model.objects.create_superuser(
        USERNAME, email="old@example.org", password=OLD_PASSWORD
    )


@pytest.fixture
def staff_group() -> Group:
    run("--staff-user-group")
    return Group.objects.get(name=STAFF_GROUP_NAME)


def run(*args: str) -> str:
    out = StringIO()
    call_command("setup-twin4dem-accounts", *args, stdout=out)
    return out.getvalue()


def test_nothing_selected_creates_no_admin(django_user_model):
    run()

    assert not django_user_model.objects.filter(username=USERNAME).exists()


def test_create_admin_without_a_password_is_an_error(monkeypatch):
    monkeypatch.delenv(ENV_PASSWORD, raising=False)

    with pytest.raises(CommandError, match=ENV_PASSWORD):
        run("--create-admin")


@pytest.mark.parametrize("password", ["", "   "])
def test_create_admin_with_a_blank_password_is_an_error(monkeypatch, password):
    monkeypatch.setenv(ENV_PASSWORD, password)

    with pytest.raises(CommandError, match=ENV_PASSWORD):
        run("--create-admin")


@pytest.fixture
def admin(admin_password, django_user_model):
    run("--create-admin")
    return django_user_model.objects.get(username=USERNAME)


@pytest.mark.parametrize("attribute", ["is_superuser", "is_staff", "is_active"])
def test_create_admin_creates_a_privileged_user(admin, attribute):
    assert getattr(admin, attribute)


def test_create_admin_sets_the_password(admin):
    assert admin.check_password(PASSWORD)


def test_create_admin_leaves_the_email_empty(admin):
    assert admin.email == ""


def test_create_admin_creates_the_default_settings(admin):
    assert admin.user_settings.filter(label=UserSettings.DEFAULT_LABEL).exists()


def test_create_admin_uses_the_configured_username(monkeypatch, django_user_model):
    expected_username = "expected_user"
    monkeypatch.setenv(ENV_PASSWORD, PASSWORD)
    monkeypatch.setenv(ENV_USERNAME, expected_username)

    run("--create-admin")

    assert django_user_model.objects.filter(username=expected_username).exists()


def test_create_admin_uses_the_configured_email(monkeypatch, django_user_model):
    expected = "root@example.org"
    monkeypatch.setenv(ENV_PASSWORD, PASSWORD)
    monkeypatch.setenv(ENV_EMAIL, expected)

    run("--create-admin")

    assert django_user_model.objects.get(username=USERNAME).email == expected


def test_create_admin_updates_the_password_of_the_existing_user(
    existing_admin, monkeypatch
):
    monkeypatch.setenv(ENV_PASSWORD, NEW_PASSWORD)

    run("--create-admin")

    existing_admin.refresh_from_db()
    assert existing_admin.check_password(NEW_PASSWORD)


def test_create_admin_does_not_create_a_second_user(existing_admin, django_user_model):
    run("--create-admin")

    assert django_user_model.objects.filter(username=USERNAME).count() == 1


def test_create_admin_keeps_the_email_when_not_configured(existing_admin):
    run("--create-admin")

    existing_admin.refresh_from_db()
    assert existing_admin.email == "old@example.org"


def test_create_admin_keeps_the_email_when_blank(existing_admin, monkeypatch):
    monkeypatch.setenv(ENV_EMAIL, "   ")

    run("--create-admin")

    existing_admin.refresh_from_db()
    assert existing_admin.email == "old@example.org"


def test_create_admin_updates_the_email_when_configured(existing_admin, monkeypatch):
    monkeypatch.setenv(ENV_EMAIL, "new@example.org")

    run("--create-admin")

    existing_admin.refresh_from_db()
    assert existing_admin.email == "new@example.org"


@pytest.mark.parametrize("attribute", ["is_superuser", "is_staff", "is_active"])
def test_create_admin_promotes_an_existing_user(
    django_user_model, admin_password, attribute
):
    user = django_user_model.objects.create_user(
        USERNAME, password=OLD_PASSWORD, is_active=False
    )

    run("--create-admin")

    user.refresh_from_db()
    assert getattr(user, attribute)


def test_nothing_selected_creates_no_staff_group():
    run()

    assert not Group.objects.filter(name=STAFF_GROUP_NAME).exists()


def test_staff_user_group_creates_group(staff_group):
    assert staff_group.name == STAFF_GROUP_NAME


def test_staff_user_group_grants_all_common_permissions(staff_group):
    expected = set(
        Permission.objects.filter(content_type__app_label="common").values_list(
            "pk", flat=True
        )
    )
    assert set(staff_group.permissions.values_list("pk", flat=True)) == expected


def test_staff_user_group_excludes_non_common_permissions(staff_group):
    assert not staff_group.permissions.exclude(
        content_type__app_label="common"
    ).exists()


def test_staff_user_group_removes_extraneous_permissions_on_rerun(staff_group):
    foreign_perm = Permission.objects.exclude(content_type__app_label="common").first()
    staff_group.permissions.add(foreign_perm)

    run("--staff-user-group")

    assert not staff_group.permissions.filter(pk=foreign_perm.pk).exists()


def test_staff_user_group_does_not_create_duplicate_group(staff_group):
    run("--staff-user-group")

    assert Group.objects.filter(name=STAFF_GROUP_NAME).count() == 1


def test_staff_user_group_backfills_existing_non_superuser_is_staff(django_user_model):
    user = django_user_model.objects.create_user("alice", password=OLD_PASSWORD)
    django_user_model.objects.filter(pk=user.pk).update(is_staff=False)

    run("--staff-user-group")

    user.refresh_from_db()
    assert user.is_staff


def test_staff_user_group_backfills_existing_non_superuser_group(django_user_model):
    user = django_user_model.objects.create_user("alice", password=OLD_PASSWORD)

    run("--staff-user-group")

    assert user.groups.filter(name=STAFF_GROUP_NAME).exists()


def test_staff_user_group_does_not_add_superuser_to_group(existing_admin):
    run("--staff-user-group")

    assert not existing_admin.groups.filter(name=STAFF_GROUP_NAME).exists()


def test_create_admin_and_staff_user_group_run_together(
    admin_password, django_user_model
):
    run("--create-admin", "--staff-user-group")

    assert (
        django_user_model.objects.filter(username=USERNAME, is_superuser=True).exists()
        and Group.objects.filter(name=STAFF_GROUP_NAME).exists()
    )
