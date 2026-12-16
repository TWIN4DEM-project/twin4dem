import pytest
from django.contrib.admin.sites import site
from django.core.management import call_command
from django.test.client import Client
from django.urls import reverse

from common.admin import (
    InstitutionAdmin,
    PartyAdmin,
    PersonAdmin,
    UserSettingsAdmin,
)
from common.admin._country import CountryAdminForm
from common.admin._party import PartyPositionInline
from common.models import (
    Country,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    Party,
    PartyPosition,
    Person,
    UserSettings,
)
from common.session import set_current_settings

pytestmark = [pytest.mark.django_db, pytest.mark.urls("tests.common.admin.urls")]

PASSWORD = "user-password"


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    """The default hasher takes about a second for each password and login."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def staff_group():
    call_command("setup-twin4dem-accounts", "--staff-user-group")


@pytest.fixture
def owner(django_user_model, staff_group):
    return django_user_model.objects.create_user("owner", password=PASSWORD)


@pytest.fixture
def other_user(django_user_model, staff_group):
    return django_user_model.objects.create_user("other", password=PASSWORD)


@pytest.fixture
def owner_client(owner) -> Client:
    client = Client()
    client.force_login(owner)
    return client


@pytest.fixture
def owner_default_settings(owner) -> UserSettings:
    return owner.user_settings.get(label=UserSettings.DEFAULT_LABEL)


@pytest.fixture
def owner_alt_settings(owner) -> UserSettings:
    return UserSettings.objects.create(user=owner, label="alt")


@pytest.fixture
def other_settings(other_user) -> UserSettings:
    return other_user.user_settings.get(label=UserSettings.DEFAULT_LABEL)


def _create_world(user_settings: UserSettings, suffix: str) -> dict:
    country = Country.objects.create(user_settings=user_settings, name=f"C-{suffix}")
    kind = InstitutionKind.objects.create(
        country=country,
        branch=InstitutionBranch.LEGISLATIVE,
        institution_name=f"Parliament-{suffix}",
        size=100,
    )
    institution = Institution.objects.create(
        kind=kind, label=f"Chamber-{suffix}", size=100
    )
    party = Party.objects.create(country=country, label=f"Party-{suffix}")
    person = Person.objects.create(country=country, name=f"Person-{suffix}")
    return {
        UserSettings: user_settings,
        Country: country,
        InstitutionKind: kind,
        Institution: institution,
        Party: party,
        Person: person,
    }


@pytest.fixture
def owner_world_a(owner_default_settings) -> dict:
    return _create_world(owner_default_settings, "a")


@pytest.fixture
def owner_world_b(owner_alt_settings) -> dict:
    return _create_world(owner_alt_settings, "b")


@pytest.fixture
def other_world(other_settings) -> dict:
    return _create_world(other_settings, "other")


def _settings_request(rf, client, user, user_settings):
    request = rf.get("/admin/")
    request.session = client.session
    if user_settings is not None:
        set_current_settings(request, user_settings)
        request.session.save()
    request.user = user
    request.current_settings = user_settings
    return request


def _usersettings_post_data(label: str, user_pk: int) -> dict:
    return {
        "user": str(user_pk),
        "label": label,
        "government_probability_for": "0.5",
        "government_connectivity_degree": "3",
        "parliament_majority_probability_for": "0.5",
        "parliament_majority_proportion": "0.51",
        "parliament_opposition_probability_for": "0.5",
        "court_probability_for": "0.5",
        "office_retention_sensitivity": "5.0",
        "social_influence_susceptibility": "0.5",
        "abstention_threshold": "0.2",
        "data_update_frequency": "10",
        "legislative_path_probability": "0.5",
        "seed": "0",
        "timelines-TOTAL_FORMS": "0",
        "timelines-INITIAL_FORMS": "0",
        "timelines-MIN_NUM_FORMS": "0",
        "timelines-MAX_NUM_FORMS": "1000",
        "countries-TOTAL_FORMS": "0",
        "countries-INITIAL_FORMS": "0",
        "countries-MIN_NUM_FORMS": "0",
        "countries-MAX_NUM_FORMS": "1000",
    }


@pytest.mark.parametrize("model", [UserSettings, Country, Institution, Party, Person])
def test_non_superuser_cannot_open_other_users_change_page(
    owner_client, other_world, model
):
    obj = other_world[model]
    url = reverse(f"admin:common_{model._meta.model_name}_change", args=[obj.pk])

    response = owner_client.get(url)

    assert response.status_code == 302


@pytest.mark.parametrize("model", [UserSettings, Country, Institution, Party, Person])
def test_non_superuser_cannot_delete_other_users_record(
    owner_client, other_world, model
):
    obj = other_world[model]
    url = reverse(f"admin:common_{model._meta.model_name}_delete", args=[obj.pk])

    owner_client.post(url, {"post": "yes"})

    assert model.objects.filter(pk=obj.pk).exists()


def test_non_superuser_cannot_access_auth_user_admin(owner_client):
    response = owner_client.get(reverse("admin:auth_user_changelist"))

    assert response.status_code == 403


def test_usersettings_add_page_hides_user_field_from_non_superuser(owner_client):
    response = owner_client.get(reverse("admin:common_usersettings_add"))

    assert 'name="user"' not in response.content.decode()


def test_usersettings_add_forces_request_user_on_forged_post(
    owner, other_user, owner_client
):
    owner_client.post(
        reverse("admin:common_usersettings_add"),
        _usersettings_post_data("forged", other_user.pk),
    )

    created = UserSettings.objects.get(label="forged")
    assert created.user == owner


def test_usersettings_change_keeps_owner_on_forged_post(
    owner, other_user, owner_client, owner_default_settings
):
    owner_client.post(
        reverse("admin:common_usersettings_change", args=[owner_default_settings.pk]),
        _usersettings_post_data("renamed", other_user.pk),
    )

    owner_default_settings.refresh_from_db()
    assert owner_default_settings.user == owner


def test_usersettings_user_fk_queryset_is_restricted_to_request_user(
    rf, owner, other_user, owner_client, owner_default_settings
):
    view = UserSettingsAdmin(UserSettings, site)
    db_field = UserSettings._meta.get_field("user")
    request = _settings_request(rf, owner_client, owner, owner_default_settings)

    formfield = view.formfield_for_foreignkey(db_field, request)

    assert list(formfield.queryset) == [owner]


@pytest.mark.parametrize("model", [Country, Institution, Party, Person])
def test_non_superuser_changelist_follows_selected_current_settings(
    owner_client, owner_alt_settings, owner_world_a, owner_world_b, other_world, model
):
    owner_client.post(
        reverse("admin:select_user_settings"), {"user_settings": owner_alt_settings.pk}
    )
    url = reverse(f"admin:common_{model._meta.model_name}_changelist")

    response = owner_client.get(url)

    assert list(response.context["cl"].queryset) == [owner_world_b[model]]


@pytest.mark.parametrize(
    "admin_cls,model,field_name,target_model",
    [
        (InstitutionAdmin, Institution, "kind", InstitutionKind),
        (PartyAdmin, Party, "country", Country),
        (PersonAdmin, Person, "country", Country),
    ],
)
def test_non_superuser_fk_choices_follow_current_settings(
    rf,
    owner,
    owner_client,
    owner_alt_settings,
    owner_world_a,
    owner_world_b,
    other_world,
    admin_cls,
    model,
    field_name,
    target_model,
):
    view = admin_cls(model, site)
    db_field = model._meta.get_field(field_name)
    request = _settings_request(rf, owner_client, owner, owner_alt_settings)

    formfield = view.formfield_for_foreignkey(db_field, request)

    assert list(formfield.queryset) == [owner_world_b[target_model]]


def test_non_superuser_chamber_choices_follow_current_settings(
    rf,
    owner,
    owner_client,
    owner_alt_settings,
    owner_world_a,
    owner_world_b,
    other_world,
):
    inline = PartyPositionInline(PartyPosition, site)
    db_field = PartyPosition._meta.get_field("chamber")
    request = _settings_request(rf, owner_client, owner, owner_alt_settings)

    formfield = inline.formfield_for_foreignkey(db_field, request)

    assert list(formfield.queryset) == [owner_world_b[Institution]]


@pytest.mark.parametrize(
    "admin_cls,model",
    [
        (InstitutionAdmin, Institution),
        (PartyAdmin, Party),
        (PersonAdmin, Person),
    ],
)
def test_non_superuser_without_current_settings_sees_no_rows(
    rf, owner, owner_client, owner_world_a, admin_cls, model
):
    view = admin_cls(model, site)
    request = _settings_request(rf, owner_client, owner, None)

    assert not view.get_queryset(request).exists()


def test_country_form_without_current_settings_reports_validation_error():
    form = CountryAdminForm(data={"name": "Nowhere"}, user_settings_id=None)

    assert not form.is_valid()
