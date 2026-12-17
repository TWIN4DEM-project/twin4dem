"""Create or update the admin superuser from environment variables.

Call this after running database migrations, including on a database that was
wiped and re-migrated. This ensures that the superuser matches the credentials
stored in the cluster secret for a given deployment site. Password resets and
role changes therefore only require a new secret and another deployment.
"""

from dataclasses import dataclass
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.core.management.base import CommandError
from django.db import transaction

DEFAULT_USERNAME = "admin"
USERNAME_ENV = "TWIN4DEM_BACKEND_ADMIN_USERNAME"
EMAIL_ENV = "TWIN4DEM_BACKEND_ADMIN_EMAIL"
PASSWORD_ENV = "TWIN4DEM_BACKEND_ADMIN_PASSWORD"


@dataclass(frozen=True)
class AdminAccount:
    """Outcome of provisioning the admin superuser.

    :param username: Username of the account that was provisioned.
    :param created: Whether a new account was created rather than an existing
        one updated. Deployments log it to tell a fresh database apart from a
        re-run against a populated one.
    """

    username: str
    created: bool


def ensure_admin_superuser() -> AdminAccount:
    """Create the admin superuser, or update it to match the environment.

    The password is never read from the database: it must be present in
    ``TWIN4DEM_BACKEND_ADMIN_PASSWORD`` on every run, allowing a rotated secret
    to take effect at the next deployment. The email is only overwritten when
    ``TWIN4DEM_BACKEND_ADMIN_EMAIL`` is set. This allows keeping an address set
    by hand.

    :returns: The provisioned account, with `created` set when the username
        did not exist before.
    :raises CommandError: If the password environment variable is missing or
        blank, because an unusable superuser would be worse than a failed
        deployment.
    """
    username = admin_username()
    password = _password()
    with transaction.atomic():
        user, created = _get_or_create(username)
        _apply_credentials(user, password)
    return AdminAccount(username=user.username, created=created)


def admin_username() -> str:
    """Return the configured admin superuser username.

    Reads ``TWIN4DEM_BACKEND_ADMIN_USERNAME`` and falls back to
    :data:`DEFAULT_USERNAME` when unset or empty.

    :returns: Username of the deployment admin account.
    """
    return os.getenv(USERNAME_ENV) or DEFAULT_USERNAME


def _password() -> str:
    password = os.getenv(PASSWORD_ENV, "").strip()
    if not password:
        raise CommandError(f"{PASSWORD_ENV} must be set to create the admin.")
    return password


def _email() -> str:
    return os.getenv(EMAIL_ENV, "").strip()


def _get_or_create(username: str) -> tuple[AbstractUser, bool]:
    return get_user_model().objects.get_or_create(username=username)


def _apply_credentials(user: AbstractUser, password: str) -> None:
    user.email = _email() or user.email
    user.is_superuser = True
    user.is_staff = True
    user.is_active = True
    user.set_password(password)
    user.save()
