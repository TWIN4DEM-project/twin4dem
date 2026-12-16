from django.contrib import admin
from django.contrib.auth import get_user_model

from ._country import CountryInline
from ..models import (
    UserSettings,
    VirtualTimeline,
)


class VirtualTimelineInline(admin.TabularInline):
    model = VirtualTimeline
    extra = 0


@admin.register(UserSettings)
class UserSettingsAdmin(admin.ModelAdmin):
    list_display = ("id", "label", "user", "data_update_frequency")
    search_fields = ("label", "user__username")
    inlines = [VirtualTimelineInline, CountryInline]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(user=request.user)

    def get_exclude(self, request, obj=None):
        if request.user.is_superuser:
            return super().get_exclude(request, obj)
        return ("user",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user" and not request.user.is_superuser:
            kwargs["queryset"] = get_user_model().objects.filter(pk=request.user.pk)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not request.user.is_superuser:
            obj.user = request.user
        super().save_model(request, obj, form, change)
