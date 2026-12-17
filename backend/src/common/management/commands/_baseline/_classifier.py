"""Role classification rules for WP4 office-holding records."""

import logging
import re

logger = logging.getLogger(__name__)

_NON_VOTING_PATTERN = re.compile(
    r"^(?:Ministre d[ée]l[ée]gu[ée]|Secr[ée]taire d['’][ÉE]tat|Haut-commissaire)"
    r"(?:\s|:|$)",
    re.IGNORECASE,
)
_VOTING_FULL_PATTERN = re.compile(
    r"^(?:Premier ministre|Ministre d['’][ÉE]tat|Ministre|Garde des sceaux"
    r"|D[ée]put[ée]|S[ée]nateur|Pr[ée]sident de l['’]Assembl[ée]e nationale)"
    r"(?:\s|:|$)",
    re.IGNORECASE,
)


def classify_office_role(role: str | None) -> tuple[bool, bool]:
    """Classify an office role into ``(can_vote, is_full_member)`` flags.

    Non-voting junior executive ranks are matched before full-minister prefixes
    so titles like ``Ministre délégué`` are excluded from full membership.
    Unrecognized titles log a warning and default to ``(False, False)``.

    :param role: Raw office role title from WP4 data, or ``None``.
    :returns: Pair ``(can_vote, is_full_member)``.
    """
    if role is None or _NON_VOTING_PATTERN.match(role):
        return False, False
    if _VOTING_FULL_PATTERN.match(role):
        return True, True
    logger.warning("Unrecognized office role %r; defaulting to non-voting.", role)
    return False, False
