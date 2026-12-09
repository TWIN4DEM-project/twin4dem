from rest_framework import routers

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
    }


router = routers.SimpleRouter()
router.register(
    "person/party-membership", PartyMembershipViewSet, basename="party-membership"
)
