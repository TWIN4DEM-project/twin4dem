import random

from common.models import (
    CabinetPayload,
    ChamberPayload,
    CourtPayload,
    InstitutionBranch,
    OfficeSpan,
    PartyPositionType,
    Simulation,
)
from simulator.common import AgentBelief, Weights
from simulator.db._resolvers import AmbiguousResolutionError, SeatAssignment
from simulator.executive import Minister
from simulator.judiciary import Judge
from simulator.legislative import MP

_WEIGHTS_COUNT = 6
_OPINION_SPREAD = 0.1
_MIN_PROBABILITY = 0.0
_MAX_PROBABILITY = 1.0
_HEAD_INFLUENCE = 1.0
_MP_INFLUENCE = 0.0
_EXECUTIVE_SUPPORT_2 = 1.0
_NO_SUPPORT = 0.0
_MP_TYPE = "MP"


def _effective(override: float | None, default: float) -> float:
    return default if override is None else override


def _random_gauss(rng: random.Random, center: float) -> float:
    while not (
        _MIN_PROBABILITY
        <= (x := rng.gauss(center, _OPINION_SPREAD))
        <= _MAX_PROBABILITY
    ):
        continue
    return x


def _random_frequency(rng: random.Random, center: float) -> float:
    return _MAX_PROBABILITY if rng.random() < center else _MIN_PROBABILITY


def _random_weights(rng: random.Random) -> Weights:
    values = [rng.expovariate(1.0) for _ in range(_WEIGHTS_COUNT)]
    total = sum(values)
    return Weights([value / total for value in values])


def _expand_labels(seats: list[SeatAssignment], size: int) -> list[str]:
    labels: list[str] = []
    for seat in seats:
        labels.extend([seat.party_label] * seat.seats)
    if len(labels) != size:
        raise ValueError(f"Seat assignments total {len(labels)}, expected {size}.")
    return labels


class AgentGenerator:
    """Generate deterministic submodel agents and peer networks for a step.

    Uses isolated :class:`random.Random` instances seeded from
    ``simulation.user_settings.seed`` and ``simulation.id`` so stochastic
    initialization is reproducible without mutating global RNG state.
    ``Weights`` and ``influence`` are keyed by agent ID for continuity across
    steps, whereas beliefs, fallback head selection, and cabinet networks vary
    by ``step_no``.

    :param simulation: Target ``Simulation`` providing ``id`` and
        ``user_settings``.
    """

    def __init__(self, simulation: Simulation) -> None:
        self._simulation = simulation

    def _rng(self, branch: str, *parts: object) -> random.Random:
        seed = self._simulation.user_settings.seed
        joined = ":".join(str(part) for part in parts)
        return random.Random(f"{seed}:{self._simulation.id}:{branch}:{joined}")

    def _agent_weights(self, branch: str, agent_id: int) -> Weights:
        return _random_weights(self._rng(branch, agent_id, "weights"))

    def _agent_influence(self, branch: str, agent_id: int, is_head: bool) -> float:
        if is_head:
            return _HEAD_INFLUENCE
        return self._rng(branch, agent_id, "influence").random()

    @staticmethod
    def _validate_spans(branch: str, size: int, spans: list[OfficeSpan]) -> None:
        if len(spans) > size:
            raise AmbiguousResolutionError(
                f"Found {len(spans)} office spans for size {size}."
            )
        head_count = sum(1 for span in spans if span.is_head)
        if head_count > 1:
            raise AmbiguousResolutionError(
                f"Found {head_count} head office spans for {branch}."
            )

    def _agent_slots(
        self, branch: str, size: int, spans: list[OfficeSpan], step_no: int
    ) -> list[tuple[int, bool]]:
        self._validate_spans(branch, size, spans)
        ordered = sorted(spans, key=lambda span: span.subject.person_id)
        real = [(span.subject.person_id, span.is_head) for span in ordered]
        synthetic = [(-idx, False) for idx in range(1, size - len(ordered) + 1)]
        return self._ensure_head(branch, real + synthetic, step_no)

    def _ensure_head(
        self, branch: str, slots: list[tuple[int, bool]], step_no: int
    ) -> list[tuple[int, bool]]:
        if not slots or any(is_head for _, is_head in slots):
            return slots
        head_idx = self._rng(branch, step_no, "head").randrange(len(slots))
        return [(agent_id, idx == head_idx) for idx, (agent_id, _) in enumerate(slots)]

    def generate_ministers(
        self,
        size: int,
        spans: list[OfficeSpan],
        seats: list[SeatAssignment],
        payload: CabinetPayload,
        *,
        step_no: int = 0,
    ) -> list[Minister]:
        """Build ``Minister`` agents from active spans and synthetic seats.

        :param size: Target cabinet size.
        :param spans: Active ``OfficeSpan`` records resolved for the cabinet.
        :param seats: Party seat assignments summing to ``size``.
        :param payload: Effective cabinet parameters.
        :param step_no: Simulation step number for per-step beliefs and head
            fallback. Defaults to ``0``.
        :returns: Ordered list of ``Minister`` agents with exactly one PM when
            ``size > 0``.
        :raises AmbiguousResolutionError: If ``spans`` exceed ``size`` or have
            multiple heads.
        :raises ValueError: If total seat counts do not match ``size``.
        """
        slots = self._agent_slots(InstitutionBranch.EXECUTIVE, size, spans, step_no)
        labels = _expand_labels(seats, size)
        prob = _effective(
            payload.probability_for,
            self._simulation.user_settings.government_probability_for,
        )
        return [
            self._build_minister(agent_id, is_pm, label, prob, step_no)
            for (agent_id, is_pm), label in zip(slots, labels, strict=True)
        ]

    def _build_minister(
        self,
        agent_id: int,
        is_pm: bool,
        party_label: str,
        probability_for: float,
        step_no: int,
    ) -> Minister:
        branch = InstitutionBranch.EXECUTIVE
        belief_rng = self._rng(branch, step_no, agent_id, "belief")
        return Minister(
            id=agent_id,
            T_i="Minister",
            P_i=party_label,
            S_i=self._agent_influence(branch, agent_id, is_pm),
            W=self._agent_weights(branch, agent_id),
            is_pm=is_pm,
            belief=AgentBelief(
                o_i=float(round(_random_gauss(belief_rng, probability_for))),
                o_sup1=_random_frequency(belief_rng, probability_for),
                o_sup2=_EXECUTIVE_SUPPORT_2,
            ),
        )

    def generate_mps(
        self,
        seats: list[SeatAssignment],
        payload: ChamberPayload,
        *,
        step_no: int = 0,
    ) -> list[MP]:
        """Build synthetic ``MP`` agents from party seat assignments.

        Assigns negative synthetic IDs (``-1, -2, ...``) and marks the first MP
        of each ``SeatAssignment`` as party/bloc head.

        :param seats: Party seat assignments summing to chamber size.
        :param payload: Effective chamber parameters.
        :param step_no: Simulation step number for per-step beliefs. Defaults
            to ``0``.
        :returns: List of ``MP`` agents across all seat assignments.
        """
        mps: list[MP] = []
        next_id = -1
        for seat in seats:
            mps.extend(self._build_party_mps(seat, payload, step_no, next_id))
            next_id -= seat.seats
        return mps

    def _build_party_mps(
        self,
        seat: SeatAssignment,
        payload: ChamberPayload,
        step_no: int,
        start_id: int,
    ) -> list[MP]:
        prob, sup1 = self._mp_belief_params(seat.position, payload)
        return [
            self._build_mp(
                start_id - offset, seat.party_label, offset == 0, prob, sup1, step_no
            )
            for offset in range(seat.seats)
        ]

    def _mp_belief_params(
        self, position: PartyPositionType, payload: ChamberPayload
    ) -> tuple[float, float]:
        settings = self._simulation.user_settings
        if position == PartyPositionType.MAJORITY:
            return (
                _effective(
                    payload.majority_probability_for,
                    settings.parliament_majority_probability_for,
                ),
                _MAX_PROBABILITY,
            )
        return (
            _effective(
                payload.opposition_probability_for,
                settings.parliament_opposition_probability_for,
            ),
            _NO_SUPPORT,
        )

    def _build_mp(
        self,
        agent_id: int,
        party_label: str,
        is_head: bool,
        probability_for: float,
        o_sup1: float,
        step_no: int,
    ) -> MP:
        branch = InstitutionBranch.LEGISLATIVE
        belief_rng = self._rng(branch, step_no, agent_id, "belief")
        return MP(
            id=agent_id,
            T_i=_MP_TYPE,
            P_i=party_label,
            S_i=_MP_INFLUENCE,
            W=self._agent_weights(branch, agent_id),
            is_head=is_head,
            belief=AgentBelief(
                o_i=float(round(_random_gauss(belief_rng, probability_for))),
                o_sup1=o_sup1,
                o_sup2=_NO_SUPPORT,
            ),
        )

    def generate_judges(
        self,
        size: int,
        spans: list[OfficeSpan],
        seats: list[SeatAssignment],
        payload: CourtPayload,
        *,
        step_no: int = 0,
    ) -> list[Judge]:
        """Build ``Judge`` agents from active spans and synthetic seats.

        :param size: Target court size.
        :param spans: Active ``OfficeSpan`` records resolved for the court.
        :param seats: Party seat assignments summing to ``size``.
        :param payload: Effective court parameters.
        :param step_no: Simulation step number for per-step beliefs and
            president fallback. Defaults to ``0``.
        :returns: Ordered list of ``Judge`` agents with exactly one president
            when ``size > 0``.
        :raises AmbiguousResolutionError: If ``spans`` exceed ``size`` or have
            multiple heads.
        :raises ValueError: If total seat counts do not match ``size``.
        """
        slots = self._agent_slots(InstitutionBranch.JUDICIARY, size, spans, step_no)
        labels = _expand_labels(seats, size)
        prob = _effective(
            payload.probability_for,
            self._simulation.user_settings.court_probability_for,
        )
        return [
            self._build_judge(agent_id, is_president, label, prob, step_no)
            for (agent_id, is_president), label in zip(slots, labels, strict=True)
        ]

    def _build_judge(
        self,
        agent_id: int,
        is_president: bool,
        party_label: str,
        probability_for: float,
        step_no: int,
    ) -> Judge:
        branch = InstitutionBranch.JUDICIARY
        belief_rng = self._rng(branch, step_no, agent_id, "belief")
        return Judge(
            id=agent_id,
            T_i="Judge",
            P_i=party_label,
            S_i=self._agent_influence(branch, agent_id, is_president),
            W=self._agent_weights(branch, agent_id),
            is_president=is_president,
            belief=AgentBelief(
                o_i=float(round(_random_gauss(belief_rng, probability_for))),
                o_sup1=_NO_SUPPORT,
                o_sup2=_NO_SUPPORT,
            ),
        )

    def build_minister_network(
        self,
        ministers: list[Minister],
        connectivity_degree: int,
        *,
        step_no: int = 0,
    ) -> dict[int, list[int]]:
        """Build a bounded-indegree peer network for cabinet ministers.

        Every non-PM minister receives an incoming edge from the prime minister
        and up to ``connectivity_degree - 1`` additional incoming edges from
        other non-PM ministers.

        :param ministers: Cabinet ministers containing at most one PM.
        :param connectivity_degree: Maximum incoming neighbor count for non-PM
            ministers (must be at least ``1``).
        :param step_no: Simulation step number for deterministic sampling.
            Defaults to ``0``.
        :returns: Mapping of each minister's ``id`` to incoming neighbor IDs.
        """
        network: dict[int, list[int]] = {m.id: [] for m in ministers}
        if len(ministers) <= 1:
            return network
        pm = next(m for m in ministers if m.is_pm)
        others = [m for m in ministers if not m.is_pm]
        remaining = self._seed_pm_edges(pm, others, connectivity_degree, network)
        rng = self._rng(InstitutionBranch.EXECUTIVE, step_no, "network")
        for minister in others:
            self._add_minister_edges(
                rng, minister, ministers, connectivity_degree, remaining, network
            )
        return network

    @staticmethod
    def _seed_pm_edges(
        pm: Minister,
        others: list[Minister],
        connectivity_degree: int,
        network: dict[int, list[int]],
    ) -> dict[int, int]:
        remaining = {m.id: connectivity_degree - 1 for m in others}
        for minister in others:
            network[minister.id].append(pm.id)
        return remaining

    @staticmethod
    def _add_minister_edges(
        rng: random.Random,
        minister: Minister,
        ministers: list[Minister],
        connectivity_degree: int,
        remaining: dict[int, int],
        network: dict[int, list[int]],
    ) -> None:
        candidates = [
            m
            for m in ministers
            if m.id != minister.id and (m.is_pm or remaining[m.id] > 0)
        ]
        degree = min(rng.randint(1, connectivity_degree), len(candidates))
        for target in rng.sample(candidates, degree):
            network[target.id].append(minister.id)
            if not target.is_pm:
                remaining[target.id] -= 1

    @staticmethod
    def build_court_network(judges: list[Judge]) -> dict[int, list[int]]:
        """Build a complete directed peer network without self-loops.

        :param judges: Judges sitting on the court.
        :returns: Mapping of each judge's ``id`` to all other judge IDs.
        """
        return {
            judge.id: [other.id for other in judges if other.id != judge.id]
            for judge in judges
        }
