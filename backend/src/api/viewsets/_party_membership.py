from rest_framework import routers, status

from api.serializers import (
    PartyMembershipCreateSerializer,
    PartyMembershipDetailSerializer,
    PartyMembershipListSerializer,
)
from common.models import PartyMembershipPeriod
from ._party_time_frame import PartyTimeFrameViewSet


class PartyMembershipViewSet(PartyTimeFrameViewSet):
    time_frame_model = PartyMembershipPeriod
    action_serializers = {
        "list": PartyMembershipListSerializer,
        "retrieve": PartyMembershipDetailSerializer,
        "create": PartyMembershipCreateSerializer,
        "update": PartyMembershipCreateSerializer,
    }

    def handle_exception(self, exc):
        """Leave ``personId`` out of a 404 body, since the ID matches no person."""
        response = super().handle_exception(exc)
        if response.status_code == status.HTTP_404_NOT_FOUND:
            response.data.pop("personId", None)
        return response


router = routers.SimpleRouter()
router.register(
    "person/party-membership", PartyMembershipViewSet, basename="party-membership"
)
