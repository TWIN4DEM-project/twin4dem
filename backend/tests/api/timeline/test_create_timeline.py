from django.http import HttpResponse
from django.urls import reverse

import pytest

from common.models import VirtualTimeline

pytestmark = pytest.mark.django_db


def _create(client, body: dict) -> HttpResponse:
    url = reverse("timeline-list")
    return client.post(url, body, content_type="application/json")


def test_create_success(admin_client, test_settings):
    response = _create(
        admin_client, {"userSettings": test_settings.id, "label": "alternate"}
    )

    timeline = VirtualTimeline.objects.get(
        user_settings=test_settings, label="alternate"
    )
    assert response.status_code == 201
    assert response.json() == {
        "id": timeline.id,
        "label": "alternate",
        "userSettings": test_settings.id,
    }


def test_superuser_creates_in_other_users_settings(admin_client, test_user_settings):
    response = _create(
        admin_client, {"userSettings": test_user_settings.id, "label": "alternate"}
    )

    assert response.status_code == 201
    assert test_user_settings.timelines.filter(label="alternate").exists()


@pytest.mark.parametrize("user_client", [["add_virtualtimeline"]], indirect=True)
def test_create_with_add_permission_success(user_client, test_user_settings):
    response = _create(
        user_client, {"userSettings": test_user_settings.id, "label": "alternate"}
    )

    assert response.status_code == 201


@pytest.mark.parametrize("user_client", [["add_virtualtimeline"]], indirect=True)
def test_create_in_other_users_settings_400(user_client, test_settings):
    response = _create(
        user_client, {"userSettings": test_settings.id, "label": "alternate"}
    )

    assert response.status_code == 400
    assert response.json() == {
        "user_settings": [f'Invalid pk "{test_settings.id}" - object does not exist.']
    }


def test_create_without_permission_forbidden(user_client, test_user_settings):
    response = _create(
        user_client, {"userSettings": test_user_settings.id, "label": "alternate"}
    )

    assert response.status_code == 403


def test_create_duplicate_label_400(admin_client, test_settings):
    response = _create(
        admin_client, {"userSettings": test_settings.id, "label": "default"}
    )

    assert response.status_code == 400
    assert response.json() == {
        "non_field_errors": [
            "A timeline with this label already exists in these settings."
        ]
    }


def test_create_without_data_400(admin_client):
    response = _create(admin_client, {})

    assert response.status_code == 400
    assert response.json() == {
        "label": ["This field is required."],
        "user_settings": ["This field is required."],
    }


@pytest.mark.parametrize("label", ["", "x" * 51], ids=["empty", "too_long"])
def test_create_invalid_label_400(admin_client, test_settings, label):
    response = _create(admin_client, {"userSettings": test_settings.id, "label": label})

    assert response.status_code == 400
    assert list(response.json()) == ["label"]


def test_create_anonymous_unauthorized(client, test_user_settings):
    response = _create(
        client, {"userSettings": test_user_settings.id, "label": "alternate"}
    )

    assert response.status_code == 401
