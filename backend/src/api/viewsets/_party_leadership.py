from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import mixins, routers, serializers, status
from rest_framework.decorators import action
from rest_framework.response import Response

from api.serializers import (
    PartyLeadershipCreateSerializer,
    PartyLeadershipDetailSerializer,
    PartyLeadershipListSerializer,
)
from common.models import PartyLeadershipStint, Person
from ._party_time_frame import PartyTimeFrameViewSet, PersonPath


class PartyLeadershipPath(PersonPath):
    """The person, and the stint if any, addressed by the route, from the URL path."""

    stint = serializers.IntegerField(required=False)


class PartyLeadershipViewSet(mixins.DestroyModelMixin, PartyTimeFrameViewSet):
    time_frame_model = PartyLeadershipStint
    path_serializer_class = PartyLeadershipPath
    http_method_names = ["get", "head", "post", "put", "delete"]
    action_serializers = {
        "list": PartyLeadershipListSerializer,
        "retrieve": PartyLeadershipDetailSerializer,
        "create": PartyLeadershipCreateSerializer,
        "update": PartyLeadershipCreateSerializer,
    }
    delete_actions = ("destroy", "destroy_stint")
    delete_path_ids = {"pk": "personId", "stint": "leadershipStintId"}

    @staticmethod
    def _path_id(value: str) -> int | str:
        return int(value) if value.isdecimal() else value

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        """Replace the leadership stints of a person.

        The person is the one in the URL: the ``personId`` of the request body
        is overridden by it. The response is the same as for :meth:`create`,
        but with a 202 status.

        .. note::
           The previous stints are deleted before the new ones are added, so
           the new stints may occupy the time frames of the old ones. Any
           error aborts the transaction, so the person keeps the previous
           stints.
        """
        person = self.get_object()
        self.perform_destroy(person)
        data = {**request.data, "personId": person.id}
        serializer = self._validate(data)
        career = self._save(serializer)
        return Response(career, status=status.HTTP_202_ACCEPTED)

    def perform_destroy(self, instance: Person) -> None:
        """Delete all leadership stints of a person.

        Serves both ``DELETE`` (through ``DestroyModelMixin.destroy``, which
        answers 204 without a body) and :meth:`update`, which clears the previous
        stints before adding the new ones.

        .. warning::
           The person is kept, overriding the mixin's default of deleting the
           instance. The person's leadership record is kept too, so :meth:`create`
           reuses it.
        """
        instance.leadership_stints.delete()

    @action(detail=True, methods=["delete"], url_path=r"(?P<stint>[^/.]+)")
    def destroy_stint(self, request, *args, **kwargs):
        """Delete one leadership stint of a person.

        The response is 204 without a body. An unknown person ID returns 404
        and a person ID that the current user should not have access to returns
        403, as for :meth:`retrieve`.

        .. note::
           The stint is looked up among the stints of the person in the URL, so
           the ID of a stint that belongs to another person answers 404. A stint
           ID that is not a number answers 400, like the person ID.
        """
        person = self.get_object()
        get_object_or_404(person.leadership_stints, pk=kwargs["stint"]).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def handle_exception(self, exc):
        """Report failures of the delete actions with the IDs from the URL.

        The body holds ``personId``, ``leadershipStintId`` (for a single stint
        only) and a ``message`` with every error, like :class:`PartyTimeFrameError`.
        The status code and headers are those chosen by DRF.

        .. note::
           The failures are rewritten here rather than in the actions because
           authentication and path errors happen before an action runs. An
           ID that is not a number is reported as it was sent.
        """
        response = super().handle_exception(exc)
        if self.action in self.delete_actions:
            ids = {
                name: self._path_id(self.kwargs[kwarg])
                for kwarg, name in self.delete_path_ids.items()
                if kwarg in self.kwargs
            }
            message = " ".join(self._messages(response.data))
            response.data = {**ids, "message": message}
        return response


router = routers.SimpleRouter()
router.register(
    "person/party-leadership", PartyLeadershipViewSet, basename="party-leadership"
)
