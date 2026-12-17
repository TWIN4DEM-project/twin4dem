"""Idempotently load the compressed baseline fixture for the admin user."""

from pathlib import Path

from django.core.management.base import BaseCommand

from ._baseline import DEFAULT_FIXTURE_PATH, load_baseline_data


class Command(BaseCommand):
    help = (
        "Idempotently load the compressed baseline fixture into the admin "
        "superuser's default UserSettings and VirtualTimeline."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--fixture",
            type=Path,
            default=DEFAULT_FIXTURE_PATH,
            help=f"Input .json.gz fixture path (default: {DEFAULT_FIXTURE_PATH}).",
        )

    def handle(self, *args, **options):
        load_baseline_data(fixture_path=options["fixture"])
