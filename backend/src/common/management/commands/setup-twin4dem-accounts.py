"""Set up the user account structure used by TWIN4DEM.

The intent is to run this script on demand, as a post-database migration step.
All tasks that can be executed with this management command are idempotent and
each of them sits behind its own flag. This choice was made to allow future
extensions without changing existing deployment wiring.
"""

from django.core.management.base import BaseCommand

from common.management.commands._accounts import (
    ensure_admin_superuser,
    ensure_social_logins,
    ensure_staff_user_group,
)


class Command(BaseCommand):
    help = (
        "Create or update user account settings needed by TWIN4DEM, such as the "
        "admin superuser, default staff group, and social login providers. All "
        "available tasks are idempotent and enabled via flags, so the command is "
        "safe to run after every migration."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--create-admin",
            action="store_true",
            help=(
                "Create or update the admin superuser from the "
                "TWIN4DEM_BACKEND_ADMIN_USERNAME, TWIN4DEM_BACKEND_ADMIN_EMAIL "
                "and TWIN4DEM_BACKEND_ADMIN_PASSWORD environment variables."
            ),
        )
        parser.add_argument(
            "--staff-user-group",
            action="store_true",
            help=(
                "Create or update the default staff group with permissions on "
                "common app models and backfill existing non-superuser accounts."
            ),
        )
        parser.add_argument(
            "--social-logins",
            action="store_true",
            help=(
                "Configure the Site domain and Google/Microsoft SocialApp entries "
                "from TWIN4DEM_BACKEND_SITE_* and TWIN4DEM_BACKEND_{GOOGLE,MICROSOFT}_* "
                "environment variables."
            ),
        )

    def handle(self, *args, **options):
        selected = [
            handler
            for flag, handler in (
                ("create_admin", self._run_create_admin),
                ("staff_user_group", self._run_staff_user_group),
                ("social_logins", self._run_social_logins),
            )
            if options[flag]
        ]
        if not selected:
            self.stdout.write("No account setup tasks selected.")
            return
        for run_task in selected:
            run_task()

    def _run_create_admin(self) -> None:
        account = ensure_admin_superuser()
        action = "Created" if account.created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(f"{action} superuser '{account.username}'.")
        )

    def _run_staff_user_group(self) -> None:
        result = ensure_staff_user_group()
        action = "Created" if result.created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action} group '{result.name}' with {result.permission_count} "
                f"permissions (backfilled {result.backfilled_users} user(s))."
            )
        )

    def _run_social_logins(self) -> None:
        result = ensure_social_logins()
        configured = ", ".join(result.configured_providers) or "none"
        skipped = ", ".join(result.skipped_providers) or "none"
        self.stdout.write(
            self.style.SUCCESS(
                f"Configured social logins (site={result.site_domain}, "
                f"enabled={configured}, skipped={skipped})."
            )
        )
