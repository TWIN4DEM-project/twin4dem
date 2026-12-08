from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import permissions, serializers, viewsets
from rest_framework.response import Response

from api.services import PersonService
from common.models import Person
from common.models.timeline import TimeFrameModel


class PartyTimeFrameFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PersonPath(serializers.Serializer):
    """The person addressed by the route, from the URL path."""

    person = serializers.IntegerField()


class PartyTimeFrameViewSet(viewsets.GenericViewSet):
    """The time frames that link people to parties, such as party leadership stints.

    Subclasses name the time frame model in ``time_frame_model`` and the serializer
    of each action in ``action_serializers``. The list shows the current time frames
    of the people the user may see, while retrieve shows all time frames of one
    person.
    """

    permission_classes = [permissions.IsAuthenticated]
    path_serializer_class = PersonPath
    time_frame_model: type[TimeFrameModel]
    action_serializers: dict[str, type[serializers.BaseSerializer]]

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        return Response(self.get_serializer(rows, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        """Get a person with all of their time frames by their ID.

        Unlike :meth:`list`, this method returns all time frames of a person, not
        just the current ones. An unknown person ID returns a 'not found'
        status, while a person ID that the current user should not have access
        to returns 403.

        .. note::
           A person id that is not a number answers 400, because the object
           lookup provided by DRF cannot validate the path parameter.
        """
        person = self._person_with_time_frames(self.get_object())
        return Response(self.get_serializer(person).data)

    def get_authenticate_header(self, request):
        return "Session"

    def get_serializer_class(self):
        return self.action_serializers[self.action]

    def get_queryset(self):
        """Select the current time frame rows to list, or the people to address.

        :meth:`list` takes the current time frames of the people the user may see,
        one row per time frame and timeline. The other actions address any person
        through the same query as :class:`AllowedPersonField`, so that
        :meth:`get_object` answers 403 for a person the user may not see,
        rather than 404.
        """
        if self.action == "list":
            return self._list_queryset(self._visible_time_frames())
        return PersonService.queryset.all()

    def get_object(self):
        """Get the person addressed by the URL, if the user may see them."""
        path = self.path_serializer_class(
            data={**self.kwargs, "person": self.kwargs["pk"]}
        )
        path.is_valid(raise_exception=True)
        person = super().get_object()
        PersonService.check_access(self.request.user, person)
        return person

    def _person_with_time_frames(self, person: Person) -> dict:
        time_frames = self._time_frame_rows(
            self.time_frame_model.objects.filter(subject__person=person)
        )
        return {"id": person.id, "name": person.name, "time_frames": time_frames}

    def _visible_time_frames(self) -> QuerySet:
        time_frames = self.time_frame_model.objects.all()
        if self.request.user.is_superuser:
            return time_frames
        return time_frames.filter(
            subject__person__country__user_settings__user=self.request.user
        )

    def _list_queryset(self, time_frames: QuerySet) -> QuerySet:
        filters = PartyTimeFrameFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        person_id = filters.validated_data.get("person")
        party_id = filters.validated_data.get("party")

        time_frames = time_frames.covering(timezone.now())
        if person_id is not None:
            time_frames = time_frames.filter(subject__person_id=person_id)
        if party_id is not None:
            time_frames = time_frames.filter(party_id=party_id)
        return self._time_frame_rows(time_frames)

    @staticmethod
    def _time_frame_rows(time_frames: QuerySet) -> QuerySet:
        # the list serializer groups the rows by person, so they are sorted by person
        return time_frames.order_by("subject__person_id", "id", "timelines__id").values(
            "id",
            "valid_from",
            "valid_to",
            "party_id",
            party_name=F("party__label"),
            timeline_id=F("timelines__id"),
            timeline=F("timelines__label"),
            person_id=F("subject__person_id"),
            person_name=F("subject__person__name"),
        )
