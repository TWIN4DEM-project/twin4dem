"""Signal handler that auto-seeds baseline fixture data for new users."""

import logging
from pathlib import Path

from django.conf import settings as dj_settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from common.management.commands._baseline import load_baseline_data
from common.models import UserSettings

logger = logging.getLogger(__name__)


@receiver(post_save, sender=dj_settings.AUTH_USER_MODEL)
def seed_baseline_for_new_user(sender, instance, created, raw=False, **kwargs):
    """Populate baseline fixture data into a new user's default settings.

    Registered after :func:`create_default_settings` so the user's default
    :class:`common.models.UserSettings` and default
    :class:`common.models.VirtualTimeline` already exist when this runs. Skips
    updates, raw fixture loads, disabled ``AUTO_SEED``, missing fixture files,
    or users without default settings.

    :param sender: The user model class emitting the signal.
    :param instance: The saved user instance.
    :param created: Whether the save inserted a new row.
    :param raw: Whether Django is loading a raw fixture without side effects.
    """
    if raw or not (created and dj_settings.AUTO_SEED):
        return
    fixture_path = Path(dj_settings.AUTO_SEED_FIXTURE_PATH)
    if not fixture_path.is_file():
        logger.warning(
            "Baseline fixture '%s' does not exist; skipping auto-seed.",
            fixture_path,
        )
        return
    user_settings = UserSettings.objects.filter(
        user=instance, label=UserSettings.DEFAULT_LABEL
    ).first()
    if user_settings is None:
        logger.warning(
            "Default UserSettings not found for user '%s'; skipping auto-seed.",
            instance,
        )
        return
    load_baseline_data(fixture_path, user_settings=user_settings)
