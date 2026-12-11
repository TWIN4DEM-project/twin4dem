import pytest
from django.urls import reverse

from common.models import UserSettings

pytestmark = pytest.mark.django_db


def _list_url() -> str:
    return reverse("timeline-list")


def test_superuser_lists_timelines_of_all_users(admin_client):
    response = admin_client.get(_list_url())

    assert response.status_code == 200
    assert response.json() == [
        {"id": 1, "label": "default", "userSettings": 1},
        {"id": 2, "label": "default", "userSettings": 2},
        {"id": 3, "label": "default", "userSettings": 3},
    ]


def test_list_shows_only_own_timelines(user_client, test_user_settings):
    own_timeline = test_user_settings.timelines.get()

    response = user_client.get(_list_url())

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": own_timeline.id,
            "label": "default",
            "userSettings": test_user_settings.id,
        }
    ]


def test_list_shows_timelines_of_every_own_user_settings(
    user_client, test_user, test_user_settings
):
    other_world = UserSettings.objects.create(user=test_user, label="other world")

    response = user_client.get(_list_url())

    assert response.status_code == 200
    assert [timeline["userSettings"] for timeline in response.json()] == [
        test_user_settings.id,
        other_world.id,
    ]


def test_list_anonymous_unauthorized(client):
    response = client.get(_list_url())

    assert response.status_code == 401
