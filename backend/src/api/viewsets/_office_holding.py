from itertools import groupby
from operator import itemgetter

from django.db import transaction
from django.db.models import F, QuerySet
from django.utils import timezone
from rest_framework import (
    mixins,
    permissions,
    routers,
    serializers,
    status,
    viewsets,
)
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, NotFound, PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from api.serializers import (
    OfficeHoldingCreateSerializer,
    OfficeHoldingListSerializer,
    OfficeHoldingSerializer,
)
from api.services import PersonService
from common.models import OfficeSpan, Person


class OfficeHoldingError(APIException):
    """A request to change the offices of a person is rejected.

    The detail is the error body containing the person's ID and a message.
    """

    default_code = "office_holding_error"

    def __init__(self, person_id: int, messages: list[str], status_code: int):
        super().__init__(" ".join(messages))
        self.detail = {"personId": person_id, "message": self.detail}
        self.status_code = status_code


class OfficeHoldingFilter(serializers.Serializer):
    person = serializers.IntegerField(required=False)
    institution = serializers.IntegerField(required=False)


class OfficeHoldingViewSet(mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = OfficeHoldingSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "head", "post", "put", "delete"]

    @classmethod
    def _messages(cls, errors) -> list[str]:
        if isinstance(errors, dict):
            errors = list(errors.values())
        if isinstance(errors, list):
            return [message for error in errors for message in cls._messages(error)]
        return [str(errors)]

    def get_serializer_class(self):
        if self.action == "list":
            return OfficeHoldingListSerializer
        if self.action in ("create", "update"):
            return OfficeHoldingCreateSerializer
        return super().get_serializer_class()

    def get_authenticate_header(self, request):
        return "Session"

    def get_queryset(self):
        spans = OfficeSpan.objects.all()
        if not self.request.user.is_superuser:
            spans = spans.filter(
                subject__person__country__user_settings__user=self.request.user
            )
        if self.action == "list":
            return self._list_queryset(spans)
        return self._retrieve_queryset(spans)

    def _list_queryset(self, spans: QuerySet) -> QuerySet:
        filters = OfficeHoldingFilter(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        person = filters.validated_data.get("person")
        institution = filters.validated_data.get("institution")
        spans = spans.covering(timezone.now())
        if person is not None:
            spans = spans.filter(subject__person_id=person)
        if institution is not None:
            spans = spans.filter(institution_id=institution)
        return self._office_rows(spans)

    def _retrieve_queryset(self, spans: QuerySet) -> QuerySet:
        try:
            spans = spans.filter(subject__person_id=self.kwargs["pk"])
        except ValueError as error:
            raise NotFound() from error
        return self._office_rows(spans)

    @staticmethod
    def _office_rows(spans: QuerySet) -> QuerySet:
        # groupby in _people_with_offices() needs the rows sorted by person
        return spans.order_by("subject__person_id", "id", "timelines__id").values(
            "id",
            "role",
            "is_head",
            "institution_id",
            person_id=F("subject__person_id"),
            person_name=F("subject__person__name"),
            timeline=F("timelines__label"),
        )

    def get_object(self) -> Person:
        """The person in the URL, if the user may see them.

        The person is looked up directly, because :meth:`get_queryset` returns
        office spans.
        """
        person = get_object_or_404(PersonService.queryset, pk=self.kwargs["pk"])
        PersonService.check_access(self.request.user, person)
        return person

    def list(self, request, *args, **kwargs):
        people = self._people_with_offices(self.filter_queryset(self.get_queryset()))
        return Response(self.get_serializer(people, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        people = self._people_with_offices(self.filter_queryset(self.get_queryset()))
        if people:
            return Response(self.get_serializer(people, many=True).data)
        if OfficeSpan.objects.filter(subject__person_id=kwargs["pk"]).exists():
            raise PermissionDenied()
        raise NotFound()

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        """Record offices that a person holds.

        The response is the same as :meth:`retrieve` after the request. All
        offices are saved in one transaction, so either all or none are added.
        """
        serializer = self._validate(request.data)
        return Response(self._save(serializer), status=status.HTTP_201_CREATED)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        """Replace the offices of the person in the URL.

        The person in the URL wins over the ``personId`` of the body. The
        response is the same as for :meth:`create`, but with a 202 status. The
        old offices are deleted before the new ones are saved, in one
        transaction, so a rejected request keeps the old offices.
        """
        person = self.get_object()
        self.perform_destroy(person)
        serializer = self._validate({**request.data, "personId": person.id})
        return Response(self._save(serializer), status=status.HTTP_202_ACCEPTED)

    def perform_destroy(self, instance: Person) -> None:
        """Delete all offices of a person.

        Serves both ``DELETE`` (through ``DestroyModelMixin.destroy``, which
        answers 204 without a body) and :meth:`update`, which deletes the old
        offices before saving the new ones.

        .. warning::
           The person is kept, overriding the mixin's default of deleting the
           instance. The person's office holding is kept too, so :meth:`create`
           reuses it.
        """
        instance.office_spans.delete()

    @action(detail=True, methods=["delete"], url_path=r"(?P<office>[^/.]+)")
    def destroy_office(self, request, *args, **kwargs):
        """Delete one office of a person.

        The response is 204 without a body. The person and their other offices
        are kept.

        .. note::
           The office is looked up among the offices of the person in the URL,
           so the ID of an office that belongs to another person answers 404.
        """
        person = self.get_object()
        get_object_or_404(person.office_spans, pk=kwargs["office"]).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _validate(self, data: dict) -> OfficeHoldingCreateSerializer:
        serializer = self.get_serializer(data=data)
        if not serializer.is_valid():
            raise OfficeHoldingError(
                data.get("personId"),
                self._messages(serializer.errors),
                status.HTTP_400_BAD_REQUEST,
            )
        return serializer

    def _save(self, serializer: OfficeHoldingCreateSerializer):
        person = serializer.save()
        people = self._people_with_offices(self._office_rows(person.office_spans))
        return OfficeHoldingSerializer(people, many=True).data

    @staticmethod
    def _people_with_offices(rows: QuerySet):
        return [
            {
                "id": person_id,
                "name": (offices := list(group))[0]["person_name"],
                "offices": offices,
            }
            for person_id, group in groupby(rows, key=itemgetter("person_id"))
        ]


router = routers.SimpleRouter()
router.register(
    "person/office-holding", OfficeHoldingViewSet, basename="office-holding"
)
