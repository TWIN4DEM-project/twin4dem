from rest_framework import routers

from api.serializers import (
    PartyMembershipDetailSerializer,
    PartyMembershipListSerializer,
)
from common.models import PartyMembershipPeriod
from ._party_period import PartyPeriodViewSet


class PartyMembershipViewSet(PartyPeriodViewSet):
    period_model = PartyMembershipPeriod
    action_serializers = {
        "list": PartyMembershipListSerializer,
        "retrieve": PartyMembershipDetailSerializer,
    }


router = routers.SimpleRouter()
router.register(
    "person/party-membership", PartyMembershipViewSet, basename="party-membership"
)
