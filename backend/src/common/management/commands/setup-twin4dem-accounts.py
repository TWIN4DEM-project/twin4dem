"""Set up the user account structure used by TWIN4DEM.

The intent is to run this script on demand, as a post-database migration step.
All tasks that can be executed with this management command are idempotent and
each of them sits behind its own flag. This choice was made to allow future
extensions without changing existing deployment wiring.
"""

from django.core.management.base import BaseCommand

from common.management.commands._accounts import ensure_admin_superuser


class Command(BaseCommand):
    help = (
        "Create or update user account settings needed by TWIN4DEM, such as the "
        "admin superuser. All available tasks are idempotent and enabled via "
        "flags, so the command is safe to run after every migration."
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

    def handle(self, *args, **options):
        if not options["create_admin"]:
            self.stdout.write("No account setup tasks selected.")
            return
        account = ensure_admin_superuser()
        action = "Created" if account.created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(f"{action} superuser '{account.username}'.")
        )
