from io import StringIO

import pytest
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialApp
from django.contrib.auth.models import Group, Permission
from django.contrib.sites.models import Site
from django.core.management import call_command
from django.core.management.base import CommandError

from common.management.commands._accounts import admin_username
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
ENV_SITE_DOMAIN = "TWIN4DEM_BACKEND_SITE_DOMAIN"
ENV_SITE_NAME = "TWIN4DEM_BACKEND_SITE_NAME"
ENV_GOOGLE_ID = "TWIN4DEM_BACKEND_GOOGLE_CLIENT_ID"
ENV_GOOGLE_SECRET = "TWIN4DEM_BACKEND_GOOGLE_CLIENT_SECRET"
ENV_MICROSOFT_ID = "TWIN4DEM_BACKEND_MICROSOFT_CLIENT_ID"
ENV_MICROSOFT_SECRET = "TWIN4DEM_BACKEND_MICROSOFT_CLIENT_SECRET"
ENV_MICROSOFT_TENANT = "TWIN4DEM_BACKEND_MICROSOFT_TENANT"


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


@pytest.fixture
def google_credentials(monkeypatch):
    monkeypatch.setenv(ENV_GOOGLE_ID, "google-client-id")
    monkeypatch.setenv(ENV_GOOGLE_SECRET, "google-client-secret")


@pytest.fixture
def microsoft_credentials(monkeypatch):
    monkeypatch.setenv(ENV_MICROSOFT_ID, "microsoft-client-id")
    monkeypatch.setenv(ENV_MICROSOFT_SECRET, "microsoft-client-secret")


def test_nothing_selected_leaves_site_and_social_apps_untouched(
    settings, google_credentials
):
    run()

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.domain == "example.com"
    assert not SocialApp.objects.exists()


def test_social_logins_updates_site_domain_from_env(settings, monkeypatch):
    monkeypatch.setenv(ENV_SITE_DOMAIN, "app.example.org")

    run("--social-logins")

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.domain == "app.example.org"


def test_social_logins_defaults_site_name_to_domain(settings, monkeypatch):
    monkeypatch.setenv(ENV_SITE_DOMAIN, "app.example.org")
    monkeypatch.delenv(ENV_SITE_NAME, raising=False)

    run("--social-logins")

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.name == "app.example.org"


def test_social_logins_uses_configured_site_name(settings, monkeypatch):
    monkeypatch.setenv(ENV_SITE_DOMAIN, "app.example.org")
    monkeypatch.setenv(ENV_SITE_NAME, "TWIN4DEM")

    run("--social-logins")

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.name == "TWIN4DEM"


def test_social_logins_truncates_default_site_name_to_max_length(settings, monkeypatch):
    long_domain = (
        "twin4dem-gp-01a19d04-7248-4162-8de8-41c232151433."
        "eu-2.open-science-cloud-user-apps.eu"
    )
    max_length = Site._meta.get_field("name").max_length
    monkeypatch.setenv(ENV_SITE_DOMAIN, long_domain)
    monkeypatch.delenv(ENV_SITE_NAME, raising=False)

    run("--social-logins")

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.domain == long_domain
    assert site.name == long_domain[:max_length]


def test_social_logins_truncates_configured_site_name_to_max_length(
    settings, monkeypatch
):
    max_length = Site._meta.get_field("name").max_length
    long_name = "T" * (max_length + 10)
    monkeypatch.setenv(ENV_SITE_DOMAIN, "app.example.org")
    monkeypatch.setenv(ENV_SITE_NAME, long_name)

    run("--social-logins")

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.name == long_name[:max_length]


def test_social_logins_keeps_existing_site_when_domain_not_configured(
    settings, monkeypatch
):
    monkeypatch.delenv(ENV_SITE_DOMAIN, raising=False)
    settings.ALLOWED_HOSTS = ["twin4dem.example.org"]

    run("--social-logins")

    site = Site.objects.get(pk=settings.SITE_ID)
    assert site.domain == "example.com"


def test_social_logins_creates_google_app(settings, google_credentials):
    run("--social-logins")

    app = SocialApp.objects.get(provider="google")
    assert app.client_id == "google-client-id"
    assert app.secret == "google-client-secret"
    assert app.name == "Google"
    assert app.sites.filter(pk=settings.SITE_ID).exists()


def test_social_logins_creates_microsoft_app_with_default_settings(
    settings, microsoft_credentials
):
    run("--social-logins")

    app = SocialApp.objects.get(provider="microsoft")
    assert app.client_id == "microsoft-client-id"
    assert app.secret == "microsoft-client-secret"
    assert app.settings == {}
    assert app.sites.filter(pk=settings.SITE_ID).exists()


def test_social_logins_sets_microsoft_tenant_when_configured(
    microsoft_credentials, monkeypatch
):
    monkeypatch.setenv(ENV_MICROSOFT_TENANT, "organizations")

    run("--social-logins")

    app = SocialApp.objects.get(provider="microsoft")
    assert app.settings == {"tenant": "organizations"}


@pytest.mark.parametrize(
    "present_env,value",
    [(ENV_GOOGLE_ID, "only-id"), (ENV_GOOGLE_SECRET, "only-secret")],
)
def test_social_logins_skips_google_when_incomplete(monkeypatch, present_env, value):
    monkeypatch.delenv(ENV_GOOGLE_ID, raising=False)
    monkeypatch.delenv(ENV_GOOGLE_SECRET, raising=False)
    monkeypatch.setenv(present_env, value)

    run("--social-logins")

    assert not SocialApp.objects.filter(provider="google").exists()


@pytest.mark.parametrize(
    "present_env,value",
    [(ENV_MICROSOFT_ID, "only-id"), (ENV_MICROSOFT_SECRET, "only-secret")],
)
def test_social_logins_skips_microsoft_when_incomplete(monkeypatch, present_env, value):
    monkeypatch.delenv(ENV_MICROSOFT_ID, raising=False)
    monkeypatch.delenv(ENV_MICROSOFT_SECRET, raising=False)
    monkeypatch.setenv(present_env, value)

    run("--social-logins")

    assert not SocialApp.objects.filter(provider="microsoft").exists()


def test_social_logins_updates_existing_app_in_place_on_rotation(
    microsoft_credentials, monkeypatch
):
    monkeypatch.setenv(ENV_MICROSOFT_TENANT, "tenant-a")
    run("--social-logins")

    monkeypatch.setenv(ENV_MICROSOFT_ID, "rotated-id")
    monkeypatch.setenv(ENV_MICROSOFT_SECRET, "rotated-secret")
    monkeypatch.delenv(ENV_MICROSOFT_TENANT, raising=False)
    run("--social-logins")

    app = SocialApp.objects.get(provider="microsoft")
    assert SocialApp.objects.filter(provider="microsoft").count() == 1
    assert app.client_id == "rotated-id"
    assert app.secret == "rotated-secret"
    assert app.settings == {}


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_social_logins_apps_resolve_via_allauth_adapter(
    rf, settings, google_credentials, microsoft_credentials, monkeypatch, provider
):
    monkeypatch.setenv(ENV_SITE_DOMAIN, "app.example.org")
    run("--social-logins")
    request = rf.get("/accounts/login/", HTTP_HOST="app.example.org")

    app = DefaultSocialAccountAdapter().get_app(request, provider=provider)

    assert app.provider == provider


def test_all_setup_flags_run_together(
    admin_password, google_credentials, microsoft_credentials, django_user_model
):
    run("--create-admin", "--staff-user-group", "--social-logins")

    assert django_user_model.objects.filter(
        username=USERNAME, is_superuser=True
    ).exists()
    assert Group.objects.filter(name=STAFF_GROUP_NAME).exists()
    assert SocialApp.objects.count() == 2


def test_admin_username_defaults_to_admin(monkeypatch):
    monkeypatch.delenv(ENV_USERNAME, raising=False)

    assert admin_username() == USERNAME


@pytest.mark.parametrize("configured", ["custom_admin", ""])
def test_admin_username_reads_env_or_falls_back(monkeypatch, configured):
    monkeypatch.setenv(ENV_USERNAME, configured)

    assert admin_username() == (configured or USERNAME)
