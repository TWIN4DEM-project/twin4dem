"""Default value factories for runtime simulation models."""

from datetime import UTC, date, datetime

_DEFAULT_START_YEARS_AGO = 10
_LEAP_FALLBACK_DAY = 28


def default_simulation_start_date() -> date:
    """Compute the default UTC simulation start date ten years in the past.

    :returns: UTC date ten years prior to today, clamping February 29 to 28.
    """
    today = datetime.now(UTC).date()
    target_year = today.year - _DEFAULT_START_YEARS_AGO
    try:
        return today.replace(year=target_year)
    except ValueError:
        return date(target_year, today.month, _LEAP_FALLBACK_DAY)
