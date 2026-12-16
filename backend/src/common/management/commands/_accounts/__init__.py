"""Provisioning of twin4dem accounts from environment variables.

The command that calls this package runs after every migration, so each task
here must be safe to repeat. An existing account is updated in place instead
of being duplicated, which keeps a re-deployed database consistent with the
credentials configured in the cluster.
"""

from ._admin import AdminAccount, ensure_admin_superuser

__all__ = ["AdminAccount", "ensure_admin_superuser"]
