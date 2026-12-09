from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import mixins, permissions, serializers, status, viewsets
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from api.services import PersonService
from common.models import Person
from common.models.timeline import TimeFrameModel


class PartyTimeFrameError(APIException):
    """A request to add time frames to a person is rejected.

    The detail is the error body containing the person's ID and a message.
    """

    default_code = "party_time_frame_error"

    def __init__(self, person_id: int, messages: list[str], status_code: int):
        super().__init__(" ".join(messages))
        # DRF turns every scalar detail into text, so the ID is added afterwards
        self.detail = {"personId": person_id, "message": self.detail}
        self.status_code = status_code


class PartyTimeFrameFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    party = serializers.IntegerField(required=False)


class PersonPath(serializers.Serializer):
    """The person addressed by the route, from the URL path."""

    person = serializers.IntegerField()


class PartyTimeFrameViewSet(mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """The time frames that link people to parties, such as party leadership stints.

    Subclasses name the time frame model in ``time_frame_model`` and the serializer
    of each action in ``action_serializers``. The list shows the current time frames
    of the people the user may see, retrieve shows all time frames of one person,
    create adds time frames to one person, update replaces them and destroy deletes
    them all. The serializer of create and update validates the person into
    ``person`` and returns the person from ``save``.
    """

    permission_classes = [permissions.IsAuthenticated]
    # without OPTIONS, because DRF would ask for the serializer of a "metadata" action
    http_method_names = ["get", "head", "post", "put", "delete"]
    path_serializer_class = PersonPath
    time_frame_model: type[TimeFrameModel]
    action_serializers: dict[str, type[serializers.BaseSerializer]]
    delete_actions = ("destroy",)
    delete_path_ids = {"pk": "personId"}

    @classmethod
    def _messages(cls, errors) -> list[str]:
        if isinstance(errors, dict):
            errors = list(errors.values())
        if isinstance(errors, list):
            return [message for error in errors for message in cls._messages(error)]
        return [str(errors)]

    @staticmethod
    def _path_id(value: str) -> int | str:
        return int(value) if value.isdecimal() else value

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

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Add time frames to a person.

        If successful, the response is the same as calling :meth:`retrieve`
        after calling this method. In terms of behavior, all database operations
        are performed within the same transaction with all-or-nothing semantics.

        .. note::
           When a time frame cannot be created because of a client error (a time
           frame that ends before it starts, for example) then a 400 response is
           returned. When the error is determined by complex model validation
           constraints, a 409 is returned. Both responses carry the person's ID
           and a message with every error.
        """
        serializer = self._validate(request.data)
        return Response(self._save(serializer), status=status.HTTP_201_CREATED)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        """Replace the time frames of a person.

        The person is the one in the URL: the ``personId`` of the request body
        is overridden by it. The response is the same as for :meth:`create`,
        but with a 202 status.

        .. note::
           The previous time frames are deleted before the new ones are added, so
           the new ones may overlap the old ones. Any error aborts the transaction,
           so the person keeps the previous time frames.
        """
        person = self.get_object()
        self.perform_destroy(person)
        data = {**request.data, "personId": person.id}
        serializer = self._validate(data)
        return Response(self._save(serializer), status=status.HTTP_202_ACCEPTED)

    def perform_destroy(self, instance: Person) -> None:
        """Delete all time frames of a person.

        Serves both ``DELETE`` (through ``DestroyModelMixin.destroy``, which
        answers 204 without a body) and :meth:`update`, which clears the previous
        time frames before adding the new ones.

        .. warning::
           The person is kept, overriding the mixin's default of deleting the
           instance. The subject of the time frames (the person's leadership or
           membership record) is kept too, so :meth:`create` reuses it.
        """
        self.time_frame_model.objects.filter(subject__person=instance).delete()

    def handle_exception(self, exc):
        """Report failures of the actions in ``delete_actions`` with the URL's IDs.

        The body holds the IDs that ``delete_path_ids`` names, such as
        ``personId``, and a ``message`` with every error, like
        :class:`PartyTimeFrameError`. The status code and headers are those chosen
        by DRF.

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

    def _validate(self, data: dict) -> serializers.BaseSerializer:
        result = self.get_serializer(data=data)
        if not result.is_valid():
            raise PartyTimeFrameError(
                data.get("personId"),
                self._messages(result.errors),
                status.HTTP_400_BAD_REQUEST,
            )
        return result

    def _save(self, input_serializer: serializers.BaseSerializer) -> dict:
        try:
            person = input_serializer.save()
        except DjangoValidationError as e:
            person_id = input_serializer.validated_data["person"].id
            raise PartyTimeFrameError(
                person_id, e.messages, status.HTTP_409_CONFLICT
            ) from e
        detail_serializer = self.action_serializers["retrieve"]
        return detail_serializer(self._person_with_time_frames(person)).data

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
