from django.contrib import messages
from django.contrib.admin import AdminSite
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import path, reverse

from common.models import UserSettings
from common.session import set_current_settings


class Twin4DemAdminSite(AdminSite):
    """The admin site exposes the global context the user works in.

    The header of the site uses a selector backed by :func:`_list_user_settings`
    that offers exactly the :class:`common.models.UserSettings` contexts the
    session selection is validated against.
    """

    @staticmethod
    def _list_user_settings(request: HttpRequest) -> QuerySet[UserSettings]:
        if not request.user.is_authenticated:
            return UserSettings.objects.none()
        if request.user.is_superuser:
            return UserSettings.objects.all()
        return request.user.user_settings.all()

    def each_context(self, request):
        context = super().each_context(request)
        context["available_user_settings"] = self._list_user_settings(request).order_by(
            "user__username", "label"
        )
        context["current_user_settings_id"] = getattr(
            request.current_settings, "pk", None
        )
        return context

    def get_urls(self):
        return [
            path(
                "user-settings/select/",
                self.admin_view(self.select_user_settings),
                name="select_user_settings",
            ),
            *super().get_urls(),
        ]

    def select_user_settings(self, request: HttpRequest) -> HttpResponseRedirect:
        """Store the submitted context in the session and return to the index.

        The lookup runs against the permitted contexts. A forged or stale id
        yields a 404: it does not reveal another user's context. Redirecting to
        the index is deliberate.

        :param request: The POST request carrying the chosen context's primary
            key under ``user_settings``.
        :returns: A redirect to the admin index, where the message confirming
            the switch is rendered.
        """
        user_settings = get_object_or_404(
            self._list_user_settings(request), pk=request.POST.get("user_settings")
        )
        set_current_settings(request, user_settings)
        messages.success(
            request,
            f"Global context set to {user_settings.label} "
            f"({user_settings.user} - {user_settings.pk}).",
        )
        return HttpResponseRedirect(reverse("admin:index"))
