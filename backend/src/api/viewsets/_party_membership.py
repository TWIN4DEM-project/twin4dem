from django.shortcuts import get_object_or_404
from rest_framework import routers, serializers, status
from rest_framework.decorators import action
from rest_framework.response import Response

from api.serializers import (
    PartyMembershipCreateSerializer,
    PartyMembershipDetailSerializer,
    PartyMembershipListSerializer,
)
from common.models import PartyMembershipPeriod
from ._party_time_frame import PartyTimeFrameViewSet, PersonPath


class PartyMembershipPath(PersonPath):
    """The person, and the membership period if any, addressed by the route."""

    membership_period = serializers.IntegerField(required=False)


class PartyMembershipViewSet(PartyTimeFrameViewSet):
    time_frame_model = PartyMembershipPeriod
    path_serializer_class = PartyMembershipPath
    action_serializers = {
        "list": PartyMembershipListSerializer,
        "retrieve": PartyMembershipDetailSerializer,
        "create": PartyMembershipCreateSerializer,
        "update": PartyMembershipCreateSerializer,
    }

    @action(detail=True, methods=["delete"], url_path=r"(?P<membership_period>[^/.]+)")
    def destroy_membership_period(self, request, *args, **kwargs):
        """Delete one membership period of a person.

        The response is 204 without a body. An unknown person ID returns 404
        and a person ID that the current user should not have access to returns
        403, as for :meth:`retrieve`.

        .. note::
           The membership period is looked up among the membership periods of the
           person in the URL, so the ID of a membership period that belongs to
           another person answers 404. A membership period ID that is not a number
           answers 400, like the person ID.
        """
        person = self.get_object()
        membership_period_id = kwargs["membership_period"]
        get_object_or_404(person.membership_periods, pk=membership_period_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def handle_exception(self, exc):
        """Report failures of the delete actions with the IDs from the URL.

        The body holds ``personId``, ``membershipPeriodId`` (for a single membership
        period only) and a ``message`` with every error. A 404 of delete per person
        has only the message, since the ID matches no person.
        """
        response = super().handle_exception(exc)
        if self.action == "destroy":
            body = {"message": " ".join(self._messages(response.data))}
            if response.status_code != status.HTTP_404_NOT_FOUND:
                body = {"personId": self._path_id(self.kwargs["pk"]), **body}
            response.data = body
        elif self.action == "destroy_membership_period":
            response.data = {
                "personId": self._path_id(self.kwargs["pk"]),
                "membershipPeriodId": self._path_id(self.kwargs["membership_period"]),
                "message": " ".join(self._messages(response.data)),
            }
        return response


router = routers.SimpleRouter()
router.register(
    "person/party-membership", PartyMembershipViewSet, basename="party-membership"
)
