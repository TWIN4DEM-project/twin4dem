from django.contrib import admin

from ..models import Country, Person
from ._scoping import scope_queryset_by_settings


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "country", "dob", "dod")
    search_fields = ("name", "country__name")

    def get_queryset(self, request):
        return scope_queryset_by_settings(
            super().get_queryset(request), request, "country__user_settings"
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "country":
            kwargs["queryset"] = scope_queryset_by_settings(
                Country.objects.all(), request, "user_settings"
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
