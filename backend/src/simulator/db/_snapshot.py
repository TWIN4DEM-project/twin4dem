from datetime import datetime
from typing import Any

from common.models import (
    CabinetPayload,
    ChamberPayload,
    CourtPayload,
    Institution,
    InstitutionBranch,
    InstitutionKind,
    OfficeSpan,
    Simulation,
)
from simulator.db._generators import AgentGenerator
from simulator.db._resolvers import (
    InstitutionResolver,
    OfficeSpanResolver,
    PartySeatResolver,
    ResolvedInstitution,
    SeatAssignment,
)
from simulator.executive import Minister
from simulator.judiciary import Judge
from simulator.legislative import MP

_INITIAL_STEP_NO = 1
_SYNTHETIC_MINISTER_PREFIX = "Minister"
_SYNTHETIC_JUDGE_PREFIX = "Judge"


class SimulationSnapshotResolver:
    """Resolve API-ready institutional params and agents for a simulation step.

    Reuses :class:`InstitutionResolver`, :class:`OfficeSpanResolver`,
    :class:`PartySeatResolver`, and :class:`AgentGenerator` so serialized agent
    identifiers and peer networks stay aligned with ``DbAdapters``.

    :param simulation: Target ``Simulation`` whose temporal snapshot is built.
    """

    def __init__(self, simulation: Simulation) -> None:
        self._simulation = simulation
        self._inst_resolver = InstitutionResolver(simulation)
        self._span_resolver = OfficeSpanResolver(simulation)
        self._seat_resolver = PartySeatResolver(simulation)
        self._generator = AgentGenerator(simulation)

    def resolve(
        self,
        *,
        step_no: int | None = None,
        valid_at: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Resolve all configured branches at the target or latest step.

        :param step_no: Optional step index override; defaults to the latest
            logged step or ``1`` when no logs exist.
        :param valid_at: Optional timestamp override; defaults to the latest
            logged timestamp or ``simulation.valid_at``.
        :returns: Ordered branch param entries for executive, legislative, and
            judiciary branches that have an institution or kind.
        """
        step, at = self._resolve_point(step_no, valid_at)
        chamber = self._resolve_chamber(at)
        branches = (
            InstitutionBranch.EXECUTIVE,
            InstitutionBranch.LEGISLATIVE,
            InstitutionBranch.JUDICIARY,
        )
        entries = [
            self._resolve_branch(branch, chamber, step, at) for branch in branches
        ]
        return [entry for entry in entries if entry is not None]

    def _resolve_point(
        self, step_no: int | None, valid_at: datetime | None
    ) -> tuple[int, datetime]:
        if step_no is not None and valid_at is not None:
            return step_no, valid_at
        latest = (
            self._simulation.log.order_by("-step_no")
            .only("step_no", "valid_at")
            .first()
        )
        step = self._pick_step(step_no, latest)
        at = self._pick_valid_at(valid_at, latest)
        return step, at

    @staticmethod
    def _pick_step(step_no: int | None, latest: Any) -> int:
        if step_no is not None:
            return step_no
        return latest.step_no if latest is not None else _INITIAL_STEP_NO

    def _pick_valid_at(self, valid_at: datetime | None, latest: Any) -> datetime:
        if valid_at is not None:
            return valid_at
        if latest is not None and latest.valid_at is not None:
            return latest.valid_at
        return self._simulation.valid_at

    def _resolve_chamber(self, at: datetime) -> Institution | None:
        try:
            return self._inst_resolver.resolve(
                InstitutionBranch.LEGISLATIVE, at
            ).institution
        except ValueError:
            return None

    def _resolve_branch(
        self,
        branch: InstitutionBranch,
        chamber: Institution | None,
        step: int,
        at: datetime,
    ) -> dict[str, Any] | None:
        try:
            resolved = self._inst_resolver.resolve(branch, at)
        except ValueError:
            return None
        match branch:
            case InstitutionBranch.EXECUTIVE:
                return self._cabinet_param(resolved, chamber, step, at)
            case InstitutionBranch.LEGISLATIVE:
                return self._parliament_param(resolved, step, at)
            case InstitutionBranch.JUDICIARY:
                return self._court_param(resolved, chamber, step, at)

    def _institution_meta(
        self, branch: InstitutionBranch, resolved: ResolvedInstitution
    ) -> tuple[int, str]:
        if resolved.institution is not None:
            return resolved.institution.id, resolved.institution.label
        kind = (
            InstitutionKind.objects.filter(
                country_id=self._simulation.country_id, branch=branch
            )
            .order_by("id")
            .first()
        )
        assert kind is not None
        return kind.id, kind.institution_name

    def _spans_for(
        self, institution: Institution | None, at: datetime
    ) -> list[OfficeSpan]:
        if institution is None:
            return []
        return self._span_resolver.resolve(institution, at)

    def _officeholder_inputs(
        self,
        branch: InstitutionBranch,
        resolved: ResolvedInstitution,
        chamber: Institution | None,
        at: datetime,
    ) -> tuple[int, str, list[OfficeSpan], list[SeatAssignment]]:
        inst_id, label = self._institution_meta(branch, resolved)
        spans = self._spans_for(resolved.institution, at)
        seats = self._seat_resolver.resolve(resolved.size, chamber, at, branch=branch)
        return inst_id, label, spans, seats

    def _cabinet_param(
        self,
        resolved: ResolvedInstitution,
        chamber: Institution | None,
        step: int,
        at: datetime,
    ) -> dict[str, Any]:
        assert isinstance(resolved.payload, CabinetPayload)
        inst_id, label, spans, seats = self._officeholder_inputs(
            InstitutionBranch.EXECUTIVE, resolved, chamber, at
        )
        ministers = self._generator.generate_ministers(
            resolved.size, spans, seats, resolved.payload, step_no=step
        )
        network = self._generator.build_minister_network(
            ministers, resolved.payload.connectivity_degree, step_no=step
        )
        return self._cabinet_payload(
            inst_id, label, resolved.payload, ministers, network, spans
        )

    @classmethod
    def _cabinet_payload(
        cls,
        inst_id: int,
        label: str,
        payload: CabinetPayload,
        ministers: list[Minister],
        network: dict[int, list[int]],
        spans: list[OfficeSpan],
    ) -> dict[str, Any]:
        outgoing = cls._invert_network(network)
        names = cls._person_names(spans)
        return {
            "type": "cabinet",
            "cabinet": {
                "id": inst_id,
                "label": label,
                "probabilityFor": payload.probability_for,
                "connectivityDegree": payload.connectivity_degree,
                "ministers": [
                    cls._serialize_minister(
                        m, list(network[m.id]), outgoing[m.id], names
                    )
                    for m in ministers
                ],
            },
        }

    def _parliament_param(
        self, resolved: ResolvedInstitution, step: int, at: datetime
    ) -> dict[str, Any]:
        assert isinstance(resolved.payload, ChamberPayload)
        inst_id, label = self._institution_meta(InstitutionBranch.LEGISLATIVE, resolved)
        seats = self._seat_resolver.resolve(
            resolved.size,
            resolved.institution,
            at,
            branch=InstitutionBranch.LEGISLATIVE,
        )
        mps = self._generator.generate_mps(seats, resolved.payload, step_no=step)
        positions = self._positions_by_party(seats)
        return {
            "type": "parliament",
            "parliament": {
                "id": inst_id,
                "label": label,
                "majorityProbabilityFor": resolved.payload.majority_probability_for,
                "oppositionProbabilityFor": resolved.payload.opposition_probability_for,
                "members": [self._serialize_mp(mp, positions) for mp in mps],
            },
        }

    def _court_param(
        self,
        resolved: ResolvedInstitution,
        chamber: Institution | None,
        step: int,
        at: datetime,
    ) -> dict[str, Any]:
        assert isinstance(resolved.payload, CourtPayload)
        inst_id, label, spans, seats = self._officeholder_inputs(
            InstitutionBranch.JUDICIARY, resolved, chamber, at
        )
        judges = self._generator.generate_judges(
            resolved.size, spans, seats, resolved.payload, step_no=step
        )
        network = self._generator.build_court_network(judges)
        return self._court_payload(
            inst_id, label, resolved.payload, judges, network, spans, seats
        )

    @classmethod
    def _court_payload(
        cls,
        inst_id: int,
        label: str,
        payload: CourtPayload,
        judges: list[Judge],
        network: dict[int, list[int]],
        spans: list[OfficeSpan],
        seats: list[SeatAssignment],
    ) -> dict[str, Any]:
        outgoing = cls._invert_network(network)
        names = cls._person_names(spans)
        positions = cls._positions_by_party(seats)
        return {
            "type": "court",
            "court": {
                "id": inst_id,
                "label": label,
                "probabilityFor": payload.probability_for,
                "judges": [
                    cls._serialize_judge(
                        j, list(network[j.id]), outgoing[j.id], names, positions
                    )
                    for j in judges
                ],
            },
        }

    @staticmethod
    def _person_names(spans: list[OfficeSpan]) -> dict[int, str]:
        return {span.subject.person_id: span.subject.person.name for span in spans}

    @staticmethod
    def _positions_by_party(seats: list[SeatAssignment]) -> dict[str, str]:
        return {seat.party_label: seat.position.value for seat in seats}

    @staticmethod
    def _append_outgoing(
        outgoing: dict[int, list[int]], target_id: int, sources: list[int]
    ) -> None:
        for source_id in sources:
            outgoing[source_id].append(target_id)

    @classmethod
    def _invert_network(cls, network: dict[int, list[int]]) -> dict[int, list[int]]:
        outgoing: dict[int, list[int]] = {node_id: [] for node_id in network}
        for target_id, sources in network.items():
            cls._append_outgoing(outgoing, target_id, sources)
        return outgoing

    @staticmethod
    def _serialize_minister(
        minister: Minister,
        incoming: list[int],
        outgoing: list[int],
        names: dict[int, str],
    ) -> dict[str, Any]:
        return {
            "id": minister.id,
            "label": names.get(
                minister.id, f"{_SYNTHETIC_MINISTER_PREFIX} {-minister.id}"
            ),
            "isPrimeMinister": minister.is_pm,
            "partyLabel": minister.P_i,
            "influence": minister.S_i,
            "weights": list(minister.W),
            "neighboursIn": incoming,
            "neighboursOut": outgoing,
        }

    @staticmethod
    def _serialize_mp(mp: MP, positions: dict[str, str]) -> dict[str, Any]:
        return {
            "id": mp.id,
            "label": f"{mp.P_i}-mp-{-mp.id}",
            "isHead": mp.is_head,
            "partyLabel": mp.P_i,
            "partyPosition": positions[mp.P_i],
            "weights": list(mp.W),
        }

    @staticmethod
    def _serialize_judge(
        judge: Judge,
        incoming: list[int],
        outgoing: list[int],
        names: dict[int, str],
        positions: dict[str, str],
    ) -> dict[str, Any]:
        return {
            "id": judge.id,
            "label": names.get(judge.id, f"{_SYNTHETIC_JUDGE_PREFIX} {-judge.id}"),
            "isPresident": judge.is_president,
            "partyLabel": judge.P_i,
            "partyPosition": positions[judge.P_i],
            "influence": judge.S_i,
            "weights": list(judge.W),
            "neighboursIn": incoming,
            "neighboursOut": outgoing,
        }
