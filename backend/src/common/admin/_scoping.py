from django.db.models import QuerySet
from django.http import HttpRequest


def scope_queryset_by_settings(
    qs: QuerySet, request: HttpRequest, lookup: str
) -> QuerySet:
    if request.user.is_superuser:
        return qs
    settings = getattr(request, "current_settings", None)
    if settings is None:
        return qs.none()
    return qs.filter(**{lookup: settings})
