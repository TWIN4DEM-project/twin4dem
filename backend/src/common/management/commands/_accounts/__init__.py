"""Provisioning of twin4dem accounts from environment variables.

The command that calls this package runs after every migration, so each task
here must be safe to repeat. An existing account is updated in place instead
of being duplicated, which keeps a re-deployed database consistent with the
credentials configured in the cluster.
"""

from ._admin import AdminAccount, admin_username, ensure_admin_superuser
from ._social import SocialLoginResult, ensure_social_logins
from ._staff_group import (
    STAFF_GROUP_NAME,
    StaffGroupResult,
    ensure_staff_user_group,
)

__all__ = [
    "AdminAccount",
    "STAFF_GROUP_NAME",
    "SocialLoginResult",
    "StaffGroupResult",
    "admin_username",
    "ensure_admin_superuser",
    "ensure_social_logins",
    "ensure_staff_user_group",
]
