"""Set up the user account structure used by TWIN4DEM.

The intent is to run this script on demand, as a post-database migration step.
All tasks that can be executed with this management command are idempotent and
each of them sits behind its own flag. This choice was made to allow future
extensions without changing existing deployment wiring.
"""

from django.core.management.base import BaseCommand

from common.management.commands._accounts import (
    ensure_admin_superuser,
    ensure_staff_user_group,
)


class Command(BaseCommand):
    help = (
        "Create or update user account settings needed by TWIN4DEM, such as the "
        "admin superuser and default staff group. All available tasks are "
        "idempotent and enabled via flags, so the command is safe to run after "
        "every migration."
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

    def handle(self, *args, **options):
        if not options["create_admin"] and not options["staff_user_group"]:
            self.stdout.write("No account setup tasks selected.")
            return
        if options["create_admin"]:
            self._run_create_admin()
        if options["staff_user_group"]:
            self._run_staff_user_group()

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
