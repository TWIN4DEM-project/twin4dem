from django.contrib import admin

from ..models import Institution, InstitutionKind, InstitutionTimeFrame
from ._scoping import scope_queryset_by_settings
from ._timeframe import TimeFrameInline, TimeFrameInlineAdminMixin, TimeFrameInlineForm


class InstitutionTimeFrameInlineForm(TimeFrameInlineForm):
    class Meta:
        model = InstitutionTimeFrame
        fields = ("valid_from", "valid_to")


class InstitutionTimeFrameInline(TimeFrameInline):
    model = InstitutionTimeFrame
    form = InstitutionTimeFrameInlineForm


@admin.register(Institution)
class InstitutionAdmin(TimeFrameInlineAdminMixin, admin.ModelAdmin):
    list_display = ("id", "label", "kind", "size")
    list_filter = ("kind__branch",)
    search_fields = ("label", "kind__institution_name")
    inlines = [InstitutionTimeFrameInline]

    def get_queryset(self, request):
        return scope_queryset_by_settings(
            super().get_queryset(request), request, "kind__country__user_settings"
        )

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "kind":
            kwargs["queryset"] = scope_queryset_by_settings(
                InstitutionKind.objects.all(), request, "country__user_settings"
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
