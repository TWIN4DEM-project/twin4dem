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
        """Report failures of delete per person with the person's ID and a message.

        A 404 body has only the message, since the ID matches no person.
        """
        response = super().handle_exception(exc)
        if self.action == "destroy":
            body = {"message": " ".join(self._messages(response.data))}
            if response.status_code != status.HTTP_404_NOT_FOUND:
                body = {"personId": self._path_id(self.kwargs["pk"]), **body}
            response.data = body
        return response


router = routers.SimpleRouter()
router.register(
    "person/party-membership", PartyMembershipViewSet, basename="party-membership"
)
