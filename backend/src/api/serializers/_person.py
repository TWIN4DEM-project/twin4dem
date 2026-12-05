from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.fields import empty

from api.services import PersonService


class AllowedPersonField(serializers.IntegerField):
    """A person by ID, only if permissions allow access to that person.

    This field has several reasons to fail resolution of the person:
    * person is not found (404)
    * a regular user attempts to access a person model that is not their own (403)
    * the ID is not an integer (400).

    .. note::
       ``NotFound`` and ``PermissionDenied`` are not validation errors: they
       abort validation and reach the exception handler of the view. Declare
       this field before the others to ensure these errors are raised before
       validation errors from other fields.
    """

    def validate_empty_values(self, data):
        if data is empty or data is None:
            raise NotFound
        return super().validate_empty_values(data)

    def to_internal_value(self, data):
        person_id = super().to_internal_value(data)
        person = get_object_or_404(PersonService.queryset.all(), pk=person_id)
        PersonService.check_access(self.context["request"].user, person)
        return person
