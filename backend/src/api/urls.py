from django.urls import path
from rest_framework.urlpatterns import format_suffix_patterns

from api import views
from api.viewsets import (
    country_router,
    institution_kind_router,
    office_holding_router,
    party_router,
    party_leadership_router,
    party_membership_router,
    party_position_router,
    person_router,
    simulation_router,
    institution_router,
    timeline_router,
)


urlpatterns = format_suffix_patterns(
    [
        path("settings/", views.list_settings, name="list-settings"),
        path("settings/<int:settings_id>/", views.get_settings, name="get-settings"),
        path(
            "simulation/<int:simulation_id>/log/",
            views.get_simulation_log,
            name="get-simulation-log",
        ),
        *country_router.urls,
        *institution_router.urls,
        *institution_kind_router.urls,
        *office_holding_router.urls,
        *party_router.urls,
        *party_leadership_router.urls,
        *party_membership_router.urls,
        *party_position_router.urls,
        *person_router.urls,
        *simulation_router.urls,
        *timeline_router.urls,
    ]
)
