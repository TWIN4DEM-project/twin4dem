"""Build the compressed baseline Django fixture from WP4 CSVs or archive."""

from pathlib import Path

from django.core.management.base import BaseCommand

from ._baseline import (
    DEFAULT_CONFLICTS_DIR,
    DEFAULT_FIXTURE_PATH,
    build_baseline_fixture,
)


class Command(BaseCommand):
    help = (
        "Convert WP4 French CSV data (from a directory or .zip archive) into a "
        "compressed Django fixture and log any office-holding size conflicts."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            type=Path,
            required=True,
            help="Path to the WP4 directory or .zip repository archive.",
        )
        parser.add_argument(
            "--output",
            type=Path,
            default=DEFAULT_FIXTURE_PATH,
            help=f"Output .json.gz fixture path (default: {DEFAULT_FIXTURE_PATH}).",
        )
        parser.add_argument(
            "--conflicts-dir",
            type=Path,
            default=DEFAULT_CONFLICTS_DIR,
            help=(
                "Directory for per-timeframe office conflict CSVs "
                f"(default: {DEFAULT_CONFLICTS_DIR})."
            ),
        )

    def handle(self, *args, **options):
        build_baseline_fixture(
            source=options["source"],
            output=options["output"],
            conflicts_dir=options["conflicts_dir"],
        )
