from django.contrib import admin

from ..models import Country, Person


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "country", "dob", "dod")
    search_fields = ("name", "country__name")

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(country__user_settings__user=request.user)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "country" and not request.user.is_superuser:
            kwargs["queryset"] = Country.objects.filter(
                user_settings__user=request.user
            )
        return super().formfield_for_foreignkey(
            db_field, request, **kwargs
        )