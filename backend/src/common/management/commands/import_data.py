import getpass
import logging
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from twin4dem_data_contracts import models as contracts

from common.models import UserSettings, VirtualTimeline

from ._data_import._api import Api
from ._data_import._exceptions import DataImportError
from ._data_import._reader import read_records
from ._data_import._writer import (
    check_person_references,
    find_settings,
    find_timeline,
    write_country,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Import data (CSV files following the twin4dem data contracts) into "
        "the default settings of a superuser, through the app's API. Every record "
        "is imported with its dates, and each cabinet, chamber or court record "
        "becomes an institution of its own. Persons are imported with their party "
        "memberships, leadership stints and offices, and with their linkage key "
        "as source id. Records that already exist are skipped, so running it "
        "again only adds what is new. A person whose source id is already in the "
        "country is skipped with their memberships, stints and offices."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "sources",
            nargs="+",
            type=Path,
            help=(
                "Folders with the CSV files to import. Each file may be in only "
                "one of them."
            ),
        )
        parser.add_argument(
            "--username",
            required=True,
            help="Superuser to log in as, who receives the imported data.",
        )
        parser.add_argument(
            "--password", help="Password of the user (asked for if not given)."
        )
        parser.add_argument(
            "--timeline",
            default=VirtualTimeline.DEFAULT_LABEL,
            help=(
                "Label of an existing timeline of the default settings, which the "
                'imported time frames are linked to (default: "default").'
            ),
        )

    def handle(self, *args, **options):
        username = options["username"]
        sources = options["sources"]
        timeline = options["timeline"]
        for source in sources:
            if not source.is_dir():
                raise CommandError(
                    f"Import source '{source}' does not exist or is not a folder."
                )
        password = options["password"] or getpass.getpass(f"Password for {username}: ")
        try:
            api = Api(username, password)
            records = read_records(sources)
            check_person_references(records)
            settings_id = find_settings(api, UserSettings.DEFAULT_LABEL)
            timeline_id = find_timeline(api, settings_id, timeline)
            with transaction.atomic():
                for country in records[contracts.Country]:
                    write_country(api, settings_id, timeline_id, country, records)
        except DataImportError as e:
            logger.error(e)
            raise CommandError("Import failed, nothing was saved.") from None

        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {', '.join(map(str, sources))} into the default "
                f"settings of {username}, on the timeline '{timeline}'."
            )
        )
        for endpoint, count in api.created.items():
            self.stdout.write(f"{endpoint}: {count} created")
        if not api.created:
            self.stdout.write("Nothing created.")
