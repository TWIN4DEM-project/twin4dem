"""Signal handlers that initialize state for newly created users."""

from django.conf import settings as dj_settings
from django.contrib.auth.models import Group
from django.db.models.signals import post_save
from django.dispatch import receiver

from common.management.commands._accounts import STAFF_GROUP_NAME
from common.models import UserSettings


@receiver(post_save, sender=dj_settings.AUTH_USER_MODEL)
def create_default_settings(sender, instance, created, **kwargs):
    """Create the default ``UserSettings`` context for each new user.

    :param sender: The user model class emitting the signal.
    :param instance: The saved user instance.
    :param created: Whether the save inserted a new row.
    """
    if not created:
        return
    UserSettings.objects.get_or_create(user=instance, label=UserSettings.DEFAULT_LABEL)


@receiver(post_save, sender=dj_settings.AUTH_USER_MODEL)
def grant_staff_access(sender, instance, created, raw=False, **kwargs):
    """Promote new users to staff and attach the default permission group.

    Attaching the group is skipped when ``twin4dem-users`` does not exist yet
    so migrations, fixtures, and isolated tests remain self-contained until
    ``setup-twin4dem-accounts --staff-user-group`` has provisioned it.

    :param sender: The user model class emitting the signal.
    :param instance: The saved user instance.
    :param created: Whether the save inserted a new row.
    :param raw: Whether Django is loading a raw fixture without side effects.
    """
    if not created or raw:
        return
    if not instance.is_staff:
        instance.is_staff = True
        instance.save(update_fields=["is_staff"])
    group = Group.objects.filter(name=STAFF_GROUP_NAME).first()
    if group is not None:
        instance.groups.add(group)
