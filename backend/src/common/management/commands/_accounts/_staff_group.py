"""Create or update the default staff group for regular users.

Deployments call this after migrations so every regular user receives staff
access to Django Admin scoped to ``common`` app models, without manual group
and permission setup on a fresh or wiped database.
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import transaction
from django.db.models import QuerySet

STAFF_GROUP_NAME = "twin4dem-users"
COMMON_APP_LABEL = "common"


@dataclass(frozen=True)
class StaffGroupResult:
    """Outcome of provisioning the default staff user group.

    :param name: Name of the group that was created or updated.
    :param created: Whether the group did not exist before this run.
    :param permission_count: Total ``common`` permissions assigned to the group.
    :param backfilled_users: Number of existing non-superuser accounts added to
        the group during this run.
    """

    name: str
    created: bool
    permission_count: int
    backfilled_users: int


def ensure_staff_user_group() -> StaffGroupResult:
    """Create the default staff group or align its permissions and members.

    Permissions are replaced with the exact set belonging to the ``common`` app
    so models added by new migrations are included while non-``common`` apps
    remain excluded. Existing non-superuser accounts are promoted to staff and
    attached to the group to keep pre-existing databases consistent.

    :returns: Summary of the provisioned group and backfilled memberships.
    """
    permissions = _common_permissions()
    with transaction.atomic():
        group, created = Group.objects.get_or_create(name=STAFF_GROUP_NAME)
        group.permissions.set(permissions)
        backfilled = _backfill_non_superusers(group)
    return StaffGroupResult(
        name=group.name,
        created=created,
        permission_count=permissions.count(),
        backfilled_users=backfilled,
    )


def _common_permissions() -> QuerySet[Permission]:
    return Permission.objects.filter(content_type__app_label=COMMON_APP_LABEL)


def _backfill_non_superusers(group: Group) -> int:
    users = get_user_model().objects.filter(is_superuser=False)
    users.filter(is_staff=False).update(is_staff=True)
    missing = list(users.exclude(groups=group))
    group.user_set.add(*missing)
    return len(missing)
