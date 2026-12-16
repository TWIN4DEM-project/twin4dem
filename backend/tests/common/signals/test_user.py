import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command

from common.management.commands._accounts import STAFF_GROUP_NAME
from common.models import UserSettings
from common.signals import grant_staff_access

pytestmark = pytest.mark.django_db

PASSWORD = "user-password"


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    """The default hasher takes about a second for each password and login."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def staff_group() -> Group:
    call_command("setup-twin4dem-accounts", "--staff-user-group")
    return Group.objects.get(name=STAFF_GROUP_NAME)


def test_new_user_gets_default_settings(django_user_model):
    user = django_user_model.objects.create_user("alice", password=PASSWORD)

    assert user.user_settings.filter(label=UserSettings.DEFAULT_LABEL).exists()


def test_new_user_is_promoted_to_staff_when_group_absent(django_user_model):
    user = django_user_model.objects.create_user("alice", password=PASSWORD)

    user.refresh_from_db()
    assert user.is_staff


def test_new_user_without_group_has_no_groups(django_user_model):
    user = django_user_model.objects.create_user("alice", password=PASSWORD)

    assert not user.groups.exists()


def test_new_user_joins_staff_group_when_group_exists(django_user_model, staff_group):
    user = django_user_model.objects.create_user("bob", password=PASSWORD)

    assert user.groups.filter(pk=staff_group.pk).exists()


def test_new_user_receives_common_permissions_from_group(
    django_user_model, staff_group
):
    user = django_user_model.objects.create_user("bob", password=PASSWORD)

    assert user.has_perm("common.view_country")


def test_new_user_excludes_non_common_permissions_from_group(
    django_user_model, staff_group
):
    user = django_user_model.objects.create_user("bob", password=PASSWORD)

    assert not user.has_perm("auth.view_user")


def test_updating_existing_user_does_not_regrant_staff(django_user_model, staff_group):
    user = django_user_model.objects.create_user("carol", password=PASSWORD)
    user.is_staff = False

    user.save()
    user.refresh_from_db()

    assert not user.is_staff


def test_updating_existing_user_does_not_reattach_group(django_user_model, staff_group):
    user = django_user_model.objects.create_user("carol", password=PASSWORD)
    user.groups.clear()

    user.save()

    assert not user.groups.exists()


def test_raw_save_does_not_promote_user(django_user_model, staff_group):
    user = django_user_model(username="raw-user")
    user.set_password(PASSWORD)
    user.save_base(raw=True)

    user.refresh_from_db()
    assert not user.is_staff


def test_raw_fixture_user_keeps_non_staff_status(test_user):
    assert not test_user.is_staff


def test_grant_staff_access_ignores_raw_signal(django_user_model, staff_group):
    user = django_user_model(username="raw-signal")
    user.save_base(raw=True)

    grant_staff_access(django_user_model, user, created=True, raw=True)

    assert not user.groups.filter(pk=staff_group.pk).exists()
