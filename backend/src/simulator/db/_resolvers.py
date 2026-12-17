from dataclasses import dataclass
from datetime import datetime
from itertools import groupby

from django.db.models import Q

from common.models import (
    CabinetPayload,
    ChamberPayload,
    CourtPayload,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    InstitutionPayload,
    OfficeSpan,
    Party,
    PartyPosition,
    PartyPositionType,
    Simulation,
)
from simulator.timeframes import get_subject_lookup, get_time_frame_lookup

_BLOC_MAP = {
    PartyPositionType.MAJORITY: PartyPositionType.MAJORITY,
    PartyPositionType.OPPOSITION: PartyPositionType.OPPOSITION,
    PartyPositionType.INDEPENDENT: PartyPositionType.OPPOSITION,
}


class AmbiguousResolutionError(ValueError):
    """Raised when temporal resolution yields more spans than necessary."""


@dataclass(frozen=True)
class ResolvedInstitution:
    """Resolved institution metadata and effective parameters for a branch."""

    institution: Institution | None
    size: int
    payload: InstitutionPayload


@dataclass(frozen=True)
class SeatAssignment:
    """Resolved party label and political bloc for one or more seats."""

    party_label: str
    position: PartyPositionType
    seats: int


class InstitutionResolver:
    """Resolve the active institution at a given timestamp.

    When an institution that's active at the given timestamp can't be found
    using the configured ``TimeFrameSubjectLookup`` implementation a fallback
    based on the appropriate institution kind is created.

    :param simulation: Target ``Simulation`` scoping country, timeline, and
        fallback ``UserSettings``.
    """

    def __init__(self, simulation: Simulation) -> None:
        self._simulation = simulation

    def resolve(self, branch: InstitutionBranch, at: datetime) -> ResolvedInstitution:
        """Resolve the institution and payload for ``branch`` at ``at``.

        :param branch: Institutional branch to resolve.
        :param at: Timezone-aware timestamp.
        :returns: ``ResolvedInstitution`` with active institution or kind
            fallback.
        :raises ValueError: If ``branch`` is invalid or the country has no
            institution or kind for ``branch``.
        """
        branch = InstitutionBranch(branch)
        institution = self._find_institution(branch, at)
        return ResolvedInstitution(
            institution=institution,
            size=(
                institution.size
                if institution is not None
                else self._fallback_kind(branch).size
            ),
            payload=self._effective_payload(institution, branch),
        )

    def _find_institution(
        self, branch: InstitutionBranch, at: datetime
    ) -> Institution | None:
        subjects = Institution.objects.filter(
            kind__country_id=self._simulation.country_id,
            kind__branch=branch,
        ).select_related("kind")
        institution_lookup = get_subject_lookup(self._simulation.timeline_id, subjects)
        return institution_lookup(at).first()

    def _fallback_kind(self, branch: InstitutionBranch) -> InstitutionKind:
        kind = (
            InstitutionKind.objects.filter(
                country_id=self._simulation.country_id, branch=branch
            )
            .order_by("id")
            .first()
        )
        if kind is None:
            raise ValueError(
                f"No {branch} institution or kind for country "
                f"{self._simulation.country_id}"
            )
        return kind

    def _fallback_payload(self, branch: InstitutionBranch) -> InstitutionPayload:
        user_settings = self._simulation.user_settings
        match branch:
            case InstitutionBranch.EXECUTIVE:
                return CabinetPayload(
                    connectivity_degree=user_settings.government_connectivity_degree,
                    probability_for=user_settings.government_probability_for,
                )
            case InstitutionBranch.LEGISLATIVE:
                return ChamberPayload(
                    majority_probability_for=(
                        user_settings.parliament_majority_probability_for
                    ),
                    opposition_probability_for=(
                        user_settings.parliament_opposition_probability_for
                    ),
                )
            case InstitutionBranch.JUDICIARY:
                return CourtPayload(probability_for=user_settings.court_probability_for)

    def _effective_payload(
        self, institution: Institution | None, branch: InstitutionBranch
    ) -> InstitutionPayload:
        fallback = self._fallback_payload(branch)
        if institution is None:
            return fallback

        raw = institution.get_payload()
        match branch:
            case InstitutionBranch.EXECUTIVE:
                return self._merge_cabinet(institution, raw, fallback)
            case InstitutionBranch.LEGISLATIVE:
                return self._merge_chamber(raw, fallback)
            case InstitutionBranch.JUDICIARY:
                return self._merge_court(raw, fallback)

    @staticmethod
    def _merge_cabinet(
        institution: Institution, raw: CabinetPayload, fallback: CabinetPayload
    ) -> CabinetPayload:
        degree = (
            raw.connectivity_degree
            if "connectivity_degree" in institution.payload
            else fallback.connectivity_degree
        )
        prob = (
            fallback.probability_for
            if raw.probability_for is None
            else raw.probability_for
        )
        return CabinetPayload(connectivity_degree=degree, probability_for=prob)

    @staticmethod
    def _merge_chamber(raw: ChamberPayload, fallback: ChamberPayload) -> ChamberPayload:
        return ChamberPayload(
            majority_probability_for=(
                fallback.majority_probability_for
                if raw.majority_probability_for is None
                else raw.majority_probability_for
            ),
            opposition_probability_for=(
                fallback.opposition_probability_for
                if raw.opposition_probability_for is None
                else raw.opposition_probability_for
            ),
        )

    @staticmethod
    def _merge_court(raw: CourtPayload, fallback: CourtPayload) -> CourtPayload:
        return CourtPayload(
            probability_for=(
                fallback.probability_for
                if raw.probability_for is None
                else raw.probability_for
            )
        )


class OfficeSpanResolver:
    """Resolve active ``OfficeSpan`` records for an institution at ``at``.

    :param simulation: Target ``Simulation`` scoping the timeline.
    """

    def __init__(self, simulation: Simulation) -> None:
        self._simulation = simulation

    def resolve(self, institution: Institution, at: datetime) -> list[OfficeSpan]:
        """Return unique-per-person overlapping office spans at ``at``.

        :param institution: Resolved institution whose officeholders to query.
        :param at: Timezone-aware simulation step timestamp.
        :returns: Deduplicated list of overlapping ``OfficeSpan`` rows.
        :raises AmbiguousResolutionError: If more people than
            ``institution.size`` hold active spans or more than one person has
            ``is_head=True``.
        """
        frames = OfficeSpan.objects.filter(
            institution=institution,
            can_vote=True,
            is_full_member=True,
        ).select_related("subject__person")
        spans = list(
            get_time_frame_lookup(self._simulation.timeline_id, frames)(at).covering(at)
        )
        unique = self._deduplicate_by_person(spans)
        self._validate(unique, institution)
        return unique

    @staticmethod
    def _deduplicate_by_person(spans: list[OfficeSpan]) -> list[OfficeSpan]:
        by_person: dict[int, OfficeSpan] = {
            key: next(spans)
            for key, spans in groupby(spans, key=lambda x: x.subject.person_id)
        }
        return list(by_person.values())

    @staticmethod
    def _validate(spans: list[OfficeSpan], institution: Institution) -> None:
        if len(spans) > institution.size:
            raise AmbiguousResolutionError(
                f"Found {len(spans)} active officeholders for "
                f"'{institution.label}' (size={institution.size})."
            )
        head_count = sum(1 for span in spans if span.is_head)
        if head_count > 1:
            raise AmbiguousResolutionError(
                f"Found {head_count} head officeholders for " f"'{institution.label}'."
            )


class PartySeatResolver:
    """Resolve party seat allocations at ``at`` across majority/opposition blocs.

    :param simulation: Target ``Simulation`` scoping country, timeline, and
        ``parliament_majority_proportion``.
    """

    def __init__(self, simulation: Simulation) -> None:
        self._simulation = simulation

    def resolve(
        self,
        size: int,
        chamber: Institution | None,
        at: datetime,
        *,
        branch: InstitutionBranch = InstitutionBranch.LEGISLATIVE,
    ) -> list[SeatAssignment]:
        """Distribute ``size`` seats across resolved parties or bloc fallbacks.

        :param size: Total number of seats to allocate.
        :param chamber: Active legislative chamber, or ``None`` for country-wide
            lookup.
        :param at: Timezone-aware simulation step timestamp.
        :param branch: Target institutional branch (``EXECUTIVE`` assigns all
            seats to the majority bloc).
        :returns: Non-empty ``SeatAssignment`` entries summing to ``size``.
        """
        if size <= 0:
            return []
        blocs = self._resolve_blocs(chamber, at)
        majority_count, opposition_count = self._bloc_counts(size, branch)
        return [
            *self._allocate_bloc(
                majority_count,
                PartyPositionType.MAJORITY,
                blocs[PartyPositionType.MAJORITY],
            ),
            *self._allocate_bloc(
                opposition_count,
                PartyPositionType.OPPOSITION,
                blocs[PartyPositionType.OPPOSITION],
            ),
        ]

    def _resolve_blocs(
        self, chamber: Institution | None, at: datetime
    ) -> dict[PartyPositionType, list[Party]]:
        blocs: dict[PartyPositionType, list[Party]] = {
            PartyPositionType.MAJORITY: [],
            PartyPositionType.OPPOSITION: [],
        }
        for pos in self._latest_positions(chamber, at):
            bloc = _BLOC_MAP[PartyPositionType(pos.position)]
            blocs[bloc].append(pos.party)
        return blocs

    def _latest_positions(
        self, chamber: Institution | None, at: datetime
    ) -> list[PartyPosition]:
        positions = self._query_positions(chamber, at)
        latest_by_party: dict[int, PartyPosition] = {}
        for pos in positions:
            latest_by_party.setdefault(pos.party_id, pos)
        return [latest_by_party[pid] for pid in sorted(latest_by_party)]

    def _query_positions(
        self, chamber: Institution | None, at: datetime
    ) -> list[PartyPosition]:
        positions = PartyPosition.objects.filter(
            party__country_id=self._simulation.country_id
        ).select_related("party")
        if chamber is not None:
            positions = positions.filter(Q(chamber=chamber) | Q(chamber__isnull=True))
        timeline_id = self._simulation.timeline_id
        lookup = get_subject_lookup(timeline_id, positions)
        return list(lookup(at))

    def _bloc_counts(self, size: int, branch: InstitutionBranch) -> tuple[int, int]:
        if branch == InstitutionBranch.EXECUTIVE:
            return size, 0
        proportion = self._simulation.user_settings.parliament_majority_proportion
        majority = round(size * proportion)
        return majority, size - majority

    @staticmethod
    def _allocate_bloc(
        count: int, bloc: PartyPositionType, parties: list[Party]
    ) -> list[SeatAssignment]:
        if count <= 0:
            return []
        if not parties:
            return [SeatAssignment(party_label=bloc.value, position=bloc, seats=count)]
        base, remainder = divmod(count, len(parties))
        allocations = [
            SeatAssignment(
                party_label=party.label,
                position=bloc,
                seats=base + int(idx < remainder),
            )
            for idx, party in enumerate(parties)
        ]
        return [seat for seat in allocations if seat.seats > 0]
