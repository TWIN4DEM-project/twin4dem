import re

import pytest

from django.contrib.auth.models import Permission
from django.test.client import Client
from django.urls import reverse

from common.models import UserSettings


pytestmark = [pytest.mark.django_db, pytest.mark.urls("tests.common.admin.urls")]

ADMIN_PAGES = ["admin:index", "admin:common_usersettings_changelist"]
SWITCHER_SELECT = re.compile(
    r'<select[^>]*name="user_settings"[^>]*>(?P<options>.*?)</select>', re.DOTALL
)


def switcher_options(response) -> str:
    match = SWITCHER_SELECT.search(response.content.decode())
    assert match is not None, "the global context switcher is missing"
    return match.group("options")


@pytest.fixture
def staff_client(staff_user):
    staff_user.user_permissions.add(
        Permission.objects.get(codename="view_usersettings")
    )
    client = Client()
    client.force_login(staff_user)
    return client


@pytest.mark.parametrize("url_name", ADMIN_PAGES)
def test_superuser_sees_every_context(admin_client, url_name):
    options = switcher_options(admin_client.get(reverse(url_name)))

    assert options.count("<option") == UserSettings.objects.count()
    for user_settings in UserSettings.objects.all():
        assert f'value="{user_settings.pk}"' in options


@pytest.mark.parametrize("url_name", ADMIN_PAGES)
def test_staff_sees_only_own_context(
    staff_client, staff_settings, test_user_settings, url_name
):
    options = switcher_options(staff_client.get(reverse(url_name)))

    assert options.count("<option") == 1
    assert f'value="{staff_settings.pk}"' in options
    assert f'value="{test_user_settings.pk}"' not in options


def test_switch_selects_context_for_next_request(admin_client, admin_user):
    selected = UserSettings.objects.create(user=admin_user, label="switched")

    response = admin_client.post(
        reverse("admin:select_user_settings"), {"user_settings": selected.pk}
    )

    assert response.status_code == 302
    options = switcher_options(admin_client.get(reverse("admin:index")))
    assert f'value="{selected.pk}" selected' in options


def test_switch_message_names_the_selected_context(admin_client, admin_user):
    selected = UserSettings.objects.create(user=admin_user, label="switched")

    admin_client.post(
        reverse("admin:select_user_settings"), {"user_settings": selected.pk}
    )
    page = admin_client.get(reverse("admin:index")).content.decode()

    assert f"Global context set to switched ({admin_user} - {selected.pk})." in page


@pytest.mark.parametrize("settings_id", ["foreign", "missing"])
def test_foreign_context_selection_is_rejected(
    staff_client, staff_settings, test_user_settings, settings_id
):
    settings_pk = (
        test_user_settings.pk
        if settings_id == "foreign"
        else test_user_settings.pk + 1000
    )

    response = staff_client.post(
        reverse("admin:select_user_settings"), {"user_settings": settings_pk}
    )

    assert response.status_code == 404
    options = switcher_options(staff_client.get(reverse("admin:index")))
    assert f'value="{staff_settings.pk}" selected' in options
