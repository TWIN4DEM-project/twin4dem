from rest_framework import routers

from api.serializers import PartyMembershipListSerializer
from common.models import PartyMembershipPeriod
from ._party_time_frame import PartyTimeFrameViewSet


class PartyMembershipViewSet(PartyTimeFrameViewSet):
    time_frame_model = PartyMembershipPeriod
    serializer_class = PartyMembershipListSerializer


router = routers.SimpleRouter()
router.register(
    "person/party-membership", PartyMembershipViewSet, basename="party-membership"
)
