from rest_framework.exceptions import PermissionDenied

from common.models import Person


class PersonService:
    """Service class for the ``Person`` model.

    Provides common functionality shared by serializers and views.

    :cvar queryset: The people to look up, with what the access check needs.
    Views addressing a person may reuse it so they run the same query.
    """

    queryset = Person.objects.select_related("country__user_settings")

    @staticmethod
    def check_access(user, person: Person) -> None:
        """Forbid a regular user to address the person of another user.

        :param user: The user making the request.
        :param person: A person fetched with :attr:`queryset`, so that its
            owner is known without another query.
        :raises rest_framework.exceptions.PermissionDenied: If the user is not
            a superuser and the person's country belongs to another user.
        """
        if not (user.is_superuser or person.country.user_settings.user_id == user.id):
            raise PermissionDenied
